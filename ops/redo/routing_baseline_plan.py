#!/usr/bin/env python3
"""三模型單跑基線（路由研究）計畫產生器：只寫計畫檔，不呼叫模型、不啟動 runner。

對應預註冊草稿 ``decisions/prereg/PREREG_DRAFT_20261130_ROUTING_BASELINE.md``。

規則（機械、不看內容）：
* 題組依 ``finalize.json`` 的完成序號排序；奇數 → 主機 1003，偶數 → 主機 1004。
* 同一組三個模型綁在同一台主機。
* 每台主機的執行順序固定：m09 全部 → 換模型量測 → m12 全部 → 換模型量測 → m27 全部。
* 只有臂 A（原樣初稿，不做修復回合），每組 2 份初稿。
* 模型檔、量化、思考設定、上下文長度、並行數一律由 ``--model-lock``（發射前由伺服器讀回）
  填入；沒給就寫成佔位字串，runner 讀到佔位模型 id 會無法連線（fail-closed）。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[2]
TEMPLATE_PLAN = REPO / "ops/d2/plans/repair_pilot_run2c_qwen9b.json"
SCORER_PATH = REPO / "ops/redo/repair_materials/scorer_v2.py"
RULES_PATH = REPO / "ops/redo/review/SCORER_V2_RULES_20261129.md"
ANALYSIS_PATH = REPO / "ops/redo/analysis/routing_baseline_analysis.py"
PREREG_PATH = "decisions/prereg/PREREG_DRAFT_20261130_ROUTING_BASELINE.md"
MODEL_TAGS = ("m09", "m12", "m27")
MODEL_ROLE = {"m09": "qwen3.5-9b", "m12": "12B（發射前讀回鎖定）", "m27": "27B（發射前讀回鎖定）"}
HOSTS = {True: "1003", False: "1004"}  # key: completion sequence is odd
HOST_ORDER = ("1003", "1004")
MIN_N = 40
TARGET_CTX = 262144
LOCK_PLACEHOLDER = "<LOCK_AT_LAUNCH:{field}:{tag}>"
LOCK_MODEL_FIELDS = ("model_id", "model_file_sha256", "quantization", "thinking")
LOCK_HOST_FIELDS = ("loaded_context_length", "models_loaded_count", "parallel")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def dump(payload: Any) -> bytes:
    return (json.dumps(payload, indent=1, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def load_sequences(materials_dir: Path, manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    """完成序號只從 finalize.json 讀（finalize 保留原序號，剔除組會留下空號）；缺檔、名單不符、序號重複或非正整數都丟錯。"""
    names = [str(s["set"]) for s in manifest.get("sets") or []]
    if not names or len(set(names)) != len(names):
        raise ValueError("manifest has no sets or duplicate set names")
    fin_path = Path(materials_dir) / "finalize.json"
    if not fin_path.is_file():
        raise ValueError("finalize.json with completion_sequences is required")
    fin = json.loads(fin_path.read_text(encoding="utf-8"))
    seqs = [int(x) for x in fin.get("completion_sequences") or []]
    if [str(x) for x in fin.get("set_names") or []] != names or len(seqs) != len(names):
        raise ValueError("finalize.json set_names must equal manifest set order")
    if len(set(seqs)) != len(seqs) or any(s <= 0 for s in seqs):
        raise ValueError("completion sequences must be unique positive integers")
    rows = [{"set": n, "sequence": s, "host": HOSTS[bool(s % 2)]} for n, s in zip(names, seqs)]
    if {r["host"] for r in rows} != set(HOST_ORDER):
        raise ValueError("both hosts must receive at least one group (runner reads an empty set list as all sets)")
    return sorted(rows, key=lambda r: r["sequence"])


def validate_lock(lock: Mapping[str, Any]) -> dict[str, Any]:
    """讀回鎖定檔：三模型、兩主機、共同上下文、每台一次只載一個模型、並行數一致。"""
    ctx = lock.get("context_length")
    if not isinstance(ctx, int) or ctx <= 0:
        raise ValueError("lock.context_length must be a positive integer")
    models = lock.get("models") or {}
    if sorted(models) != sorted(MODEL_TAGS):
        raise ValueError("lock.models must have exactly m09, m12, m27")
    parallels = set()
    for tag in MODEL_TAGS:
        m = models[tag]
        for f in LOCK_MODEL_FIELDS:
            if m.get(f) in (None, ""):
                raise ValueError(f"lock.models.{tag}.{f} missing")
        hosts = m.get("hosts") or {}
        if sorted(hosts) != sorted(HOST_ORDER):
            raise ValueError(f"lock.models.{tag}.hosts must have 1003 and 1004")
        for h in HOST_ORDER:
            hr = hosts[h]
            for f in LOCK_HOST_FIELDS:
                if hr.get(f) is None:
                    raise ValueError(f"lock.models.{tag}.hosts.{h}.{f} missing")
            if hr["loaded_context_length"] != ctx:
                raise ValueError("loaded context length differs from the common context length")
            if hr["models_loaded_count"] != 1:
                raise ValueError("each host must have exactly one model loaded")
            parallels.add(hr["parallel"])
    if len(parallels) != 1:
        raise ValueError("parallel must be identical across models and hosts")
    return {"context_length": ctx, "parallel": parallels.pop(), "models": models}


def provider_for(template: Mapping[str, Any], host: str) -> dict[str, Any]:
    src = next(p for p in template["providers"] if str(p.get("name", "")).endswith(host))
    return copy.deepcopy(src)


def make_plan(*, template: Mapping[str, Any], tag: str, host: str, sets: list[str], seqs: list[int],
              materials_dir: str, manifest_sha: str, lock: Mapping[str, Any] | None,
              shas: Mapping[str, str], step: int) -> dict[str, Any]:
    root = f"routebase_{tag}_{host}"
    plan = copy.deepcopy(dict(template))
    prov = provider_for(template, host)
    prov["sets"] = sets
    if lock is None:
        prov["model"] = LOCK_PLACEHOLDER.format(field="model_id", tag=tag)
        prov["thinking"] = LOCK_PLACEHOLDER.format(field="thinking", tag=tag)
        prov["ctx"] = LOCK_PLACEHOLDER.format(field="context_length", tag="all")
        prov["parallel"] = prov["jobs"] = LOCK_PLACEHOLDER.format(field="parallel", tag="all")
        model_lock: dict[str, Any] = {f: LOCK_PLACEHOLDER.format(field=f, tag=tag) for f in LOCK_MODEL_FIELDS}
    else:
        m = lock["models"][tag]
        prov["model"] = m["model_id"]
        prov["thinking"] = m["thinking"]
        prov["ctx"] = lock["context_length"]
        prov["parallel"] = prov["jobs"] = lock["parallel"]
        model_lock = {f: m[f] for f in LOCK_MODEL_FIELDS}
        model_lock["host_readback"] = m["hosts"][host]
    plan["id"] = root
    plan["status"] = "DRAFT — DO NOT LAUNCH（路由基線計畫，機械產生；凍結與簽核前不得發射）"
    plan["purpose"] = ("三模型單跑基線：只有臂 A（原樣初稿、不做修復回合），每組 2 份初稿；"
                       "兩階段升級是事後離線組合，不在 runner 內執行。本檔不授權發射。")
    plan["arms"] = ["A"]
    plan["arm_aliases"] = {}
    plan["providers"] = [prov]
    plan["materials"] = [{"dir": materials_dir, "manifest_sha256": manifest_sha, "sets": sets}]
    plan["agentcfg"] = {"dir": LOCK_PLACEHOLDER.format(field="agentcfg_dir", tag=tag), "copy": ["models.json"],
                        "models_json_sha256": LOCK_PLACEHOLDER.format(field="models_json_sha256", tag=tag),
                        "note": "每個模型一份 models.json；路徑與 sha256 於發射前讀回後填入"}
    plan["alignment"] = {"report": LOCK_PLACEHOLDER.format(field="alignment_report", tag="all"),
                         "loaded_context_length": prov["ctx"], "hosts": list(HOST_ORDER),
                         "decision": "三模型兩主機同一上下文長度；每台一次只載入一個模型"}
    plan["routing_baseline"] = {"model_tag": tag, "model_role": MODEL_ROLE[tag], "host": host, "root_name": root,
                                "execution_step": step, "completion_sequences": seqs, "model_lock": model_lock,
                                "assignment_rule": "completion sequence odd -> 1003, even -> 1004; all three models of a group on the same host"}
    plan["roots"] = f"one root: {root}"
    plan["scoring"] = {"scorer_version": "v2.1", "sensitivity_scorer_version": "v2",
                       "scorer": "ops/redo/repair_materials/scorer_v2.py", "scorer_sha256": shas["scorer"],
                       "rules": "ops/redo/review/SCORER_V2_RULES_20261129.md", "rules_sha256": shas["rules"],
                       "analysis": "ops/redo/analysis/routing_baseline_analysis.py", "analysis_sha256": shas["analysis"],
                       "score_after_batch_complete": True,
                       "note": "全批（三模型 × 兩台）完成前不評分"}
    prereg = dict(plan.get("prereg") or {})
    prereg.update({"status": "DRAFT", "draft_prereg": PREREG_PATH, "scorer_version": "v2.1",
                   "sensitivity_scorer_version": "v2", "score_after_batch_complete": True})
    plan["prereg"] = prereg
    return plan


def build(*, materials_dir: Path, materials_dir_label: str, n_frozen: int, template: Mapping[str, Any],
          lock: Mapping[str, Any] | None, shas: Mapping[str, str]) -> dict[str, bytes]:
    """回傳 {檔名: 位元組}；純函式，同輸入同輸出。"""
    if n_frozen < MIN_N:
        raise ValueError(f"frozen N={n_frozen} is below the minimum {MIN_N}")
    manifest_path = Path(materials_dir) / "manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    rows = load_sequences(materials_dir, manifest)
    if len(rows) != n_frozen:
        raise ValueError(f"manifest has {len(rows)} sets but frozen N is {n_frozen}")
    lk = validate_lock(lock) if lock is not None else None
    manifest_sha = sha256_bytes(manifest_bytes)
    files: dict[str, bytes] = {}
    order = []
    for host in HOST_ORDER:
        host_rows = [r for r in rows if r["host"] == host]
        sets = [r["set"] for r in host_rows]
        seqs = [r["sequence"] for r in host_rows]
        step = 0
        for i, tag in enumerate(MODEL_TAGS):
            if i > 0:
                step += 1
                order.append({"host": host, "step": step, "kind": "switch_measure", "from_model": MODEL_TAGS[i - 1],
                              "to_model": tag, "record": ["unload_s", "load_s", "first_long_request_s"],
                              "note": "S＝卸載＋載入＋第一個長上下文請求；寫入 switch_timing.json"})
            step += 1
            name = f"routebase_{tag}_{host}.json"
            data = dump(make_plan(template=template, tag=tag, host=host, sets=sets, seqs=seqs,
                                  materials_dir=materials_dir_label, manifest_sha=manifest_sha, lock=lk,
                                  shas=shas, step=step))
            files[name] = data
            order.append({"host": host, "step": step, "kind": "run_model", "model_tag": tag, "plan_file": name,
                          "plan_sha256": sha256_bytes(data), "root_name": f"routebase_{tag}_{host}",
                          "sets": sets, "completion_sequences": seqs})
    index = {"schema": "vacant.routing_baseline.plans/1", "status": "DRAFT — DO NOT LAUNCH",
             "n_frozen": n_frozen, "manifest_sha256": manifest_sha, "model_lock_present": lk is not None,
             "common_context_length": lk["context_length"] if lk else LOCK_PLACEHOLDER.format(field="context_length", tag="all"),
             "target_context_length": TARGET_CTX,
             "assignment_rule": "completion sequence odd -> 1003, even -> 1004",
             "execution_order_per_host": "m09 all -> switch measure -> m12 all -> switch measure -> m27 all",
             "hosts_run_in_parallel": True, "one_model_loaded_per_host": True,
             "scorer_sha256": shas["scorer"], "rules_sha256": shas["rules"], "analysis_sha256": shas["analysis"],
             "execution_order": order}
    files["index.json"] = dump(index)
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="routing baseline plan generator (writes plans only)")
    ap.add_argument("--materials-dir", type=Path, required=True)
    ap.add_argument("--materials-dir-label", default="${D2_PRIVATE}/<routing_materials_dir>",
                    help="寫進計畫檔的教材路徑（用環境變數形式，不寫家目錄路徑）")
    ap.add_argument("--n-frozen", type=int, required=True)
    ap.add_argument("--model-lock", type=Path)
    ap.add_argument("--template", type=Path, default=TEMPLATE_PLAN)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)
    lock = json.loads(args.model_lock.read_text(encoding="utf-8")) if args.model_lock else None
    shas = {"scorer": sha256_file(SCORER_PATH), "rules": sha256_file(RULES_PATH), "analysis": sha256_file(ANALYSIS_PATH)}
    files = build(materials_dir=args.materials_dir, materials_dir_label=args.materials_dir_label,
                  n_frozen=args.n_frozen, template=json.loads(args.template.read_text(encoding="utf-8")),
                  lock=lock, shas=shas)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in sorted(files.items()):
        (args.out_dir / name).write_bytes(data)
    print(f"wrote {len(files)} files to {args.out_dir.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
