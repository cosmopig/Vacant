#!/usr/bin/env python3
"""pilot V 並行執行器：只給第二模型的本機小批用（Gemma 4 31B，DGX Spark）。

不改 `run_model.py`、`arms.py`、`score.py`、cases、prompts 的任何一個位元。
`arms.Driver.run_case` 每一案都從頭建自己的狀態（義務、紀錄、退回次數），案與案之間不共享，
所以把（臂, 案）當成獨立的工作單元，交給 N 個執行緒跑；每一個工作單元裡的呼叫順序、
提示、退回規則都和 `Driver.run()` 完全相同。

- 工作順序是逐案輪替三臂（案1:臂一,臂二,臂三；案2:…），讓三臂大致在同樣的伺服器負載下被呼叫。
- 每個執行緒各有一個 `run_model.CallRecorder`（各自寫 `workers/w<k>/calls.jsonl`）；
  全部跑完後依 `started_at` 合併成 `calls.jsonl`，每列加上 `worker` 與 `global_order`。
- `results.json` 依 `arms.ARMS` 與 cases 的原順序組回，格式與 `run_model.py` 相同；
  計分、配對表、分析沿用 `run_model.py` 的同一組函式。
- 伺服器端並行時，即使 seed 固定，取樣結果也不保證與一通接一通時逐位元相同
  （批次組成會影響數值）。這一點寫在補充預註冊的限制裡。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import arms  # noqa: E402
import run_model as rm  # noqa: E402


def run(args: argparse.Namespace) -> dict:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    base_url = args.base_url.rstrip("/")
    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    started_at = rm.utc_now()
    models_response, model_attempts = rm.call_with_retries("GET", base_url + "/models", api_key=api_key)

    cases_path, expected_path = Path(args.cases), Path(args.expected)
    cases = rm.load_json(cases_path)

    wroot = out_dir / "workers"
    wroot.mkdir(exist_ok=True)
    local = threading.local()
    recorders: list = []
    lock = threading.Lock()

    def recorder():
        if not hasattr(local, "rec"):
            with lock:
                k = len(recorders)
                d = wroot / f"w{k}"
                d.mkdir(exist_ok=True)
                rec = rm.CallRecorder(args, d, api_key)
                rec.worker = k
                recorders.append(rec)
            local.rec = rec
        return local.rec

    jobs = [(arm, case) for case in cases["cases"] for arm in arms.ARMS]

    def work(job):
        arm, case = job
        drv = arms.Driver(arm, cases, recorder().for_arm(arm))
        return arm, case["case_id"], drv.run_case(case).as_dict()

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            done = list(ex.map(work, jobs))
    finally:
        for r in recorders:
            r.close()

    by_key = {(arm, cid): row for arm, cid, row in done}
    results = {arm: [by_key[(arm, c["case_id"])] for c in cases["cases"]] for arm in arms.ARMS}

    rows = []
    for r in recorders:
        for row in r.rows:
            row["worker"] = r.worker
            rows.append(row)
    rows.sort(key=lambda x: (x["started_at"], x["worker"], x["call_seq"]))
    with (out_dir / "calls.jsonl").open("w", encoding="utf-8") as fh:
        for i, row in enumerate(rows, 1):
            row["global_order"] = i
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    expected = rm.load_json(expected_path)
    rm.write_json(out_dir / "results.json", results, indent=1)
    score_report = rm.load_pilot_score().score(results, cases, expected)
    rm.write_json(out_dir / "score.json", score_report)
    pair_report = rm.paired_v2(results, expected)
    rm.write_json(out_dir / "paired_v2.json", pair_report)
    analysis = rm.build_analysis(results, cases, expected, score_report, rows)
    analysis["paired_v2"] = pair_report
    rm.write_json(out_dir / "analysis.json", analysis)

    params = rm.parameter_dict(args)
    rm.write_json(out_dir / "run_manifest.json", {
        "parameters": params,
        "workers": args.workers,
        "runner": "run_model_parallel.py (wraps run_model.py functions; arms.Driver.run_case per (arm, case))",
        "job_order": "case-major, arms interleaved in arms.ARMS order",
        "input_sha256": rm.input_hashes(cases_path, expected_path),
        "endpoint_reported_model_id": rm.endpoint_model_id(models_response, args.model),
        "endpoint_models_response": models_response,
        "endpoint_models_transport_attempts": model_attempts,
        "started_at": started_at,
        "finished_at": rm.utc_now(),
        "arm_order": list(arms.ARMS),
        "n_cases": len(cases["cases"]),
        "call_status_counts": {
            "ok": sum(r["status"] == "ok" for r in rows),
            "infra_void": sum(r["status"] == "infra_void" for r in rows),
        },
    })
    return {"results": results, "score": score_report, "paired_v2": pair_report, "analysis": analysis}


def parse_args(argv=None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--workers", type=int, default=1)
    w, rest = ap.parse_known_args(argv)
    ns = rm.parse_args(rest)
    ns.workers = w.workers
    return ns


def main(argv=None) -> int:
    run(parse_args(argv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
