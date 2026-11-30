#!/usr/bin/env python3
"""measure_trace_decode — 唯讀量測：一萬筆病歷鏈的體積、解碼時間、全鏈驗章時間、HTML 大小。

只在暫存目錄裡用 `Recorder` 的公開介面（`prompt`／`pre`／`post`／`append`）合成一條鏈；
`VACANT_HOME` 指到暫存目錄，**不碰真實的 `$VACANT_HOME`**，結束後整個刪掉。不改紀錄格式、不呼叫模型、不連網。
設計：`docs/research/RECORD_DECODER_DESIGN_20261130.md`（B1、B6）。

用法：python3 tools/research/measure_trace_decode.py [--n 10000] [--out FILE]
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time

REPO = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def synth(n: int, base: pathlib.Path, *, phase3: bool = False,
          step_start_mode: str = "default") -> pathlib.Path:
    """n 筆（含維護事件）：每 50 步一個使用者要求＋一次驗收（交替退回／放行），每 5 步一個子 agent 步。
    `phase3=True` 時加入第三期事件：子 agent start／stop、review checks／delivery 連結、與慢工具（5%）的
    `step_start`。`step_start_mode="every"` 時每一步都寫 `step_start`（用於量測 +30% 門檻）。"""
    from vacant_network.intake import keys
    from vacant_network.trace.recorder import Actor, Recorder
    keys.init_local()
    ws = base / "ws"
    ws.mkdir()
    rec = Recorder(ws)
    if step_start_mode == "every":
        rec.step_start_delay_s = 0.0
    elif step_start_mode == "none":
        rec.step_start_delay_s = -1.0
    main, child = Actor("claude", "S"), Actor("claude", "S", agent="a1", agent_type="Explore")
    i = 0
    while True:
        k = len(rec.events()) if i % 500 == 0 else None
        if k is not None and k >= n:
            break
        if i % 50 == 0:
            rec.prompt(f"request {i}: update the files and run the tests", session="S")
            if phase3:
                rec.subagent(child, phase="start", task=f"explore task {i}",
                             parent_session_id="S")
        who = child if i % 5 == 4 else main
        tool, inp = (("Bash", {"command": f"python3 -m pytest -q tests/t{i % 9}.py"}) if i % 3 == 0 else
                     ("Read", {"file_path": str(ws / f"f{i % 11}.txt")}) if i % 3 == 1 else
                     ("Write", {"file_path": str(ws / f"f{i % 11}.txt"), "content": f"v{i}"}))
        pend = rec.pre(f"t{i}", who, tool, inp)
        if phase3 and step_start_mode == "default" and i % 20 == 0:
            # 模擬 5% 的工具跑超過門檻秒數（> 3.0s）而寫入簽章 step_start
            rec.emit_overdue_step_starts(now=float(pend["t0"]) + rec.step_start_delay_s + 0.1)
        if tool == "Write":
            (ws / f"f{i % 11}.txt").write_text(f"v{i}\n")
        rec.post(f"t{i}", who, tool, inp, {"stdout": "ok"})
        if i % 50 == 49:
            if phase3:
                rec.subagent(child, phase="stop", reason="completed", report=f"done {i}",
                             parent_session_id="S")
            act = "continue" if (i // 50) % 2 == 0 else "allow"
            rev: dict = {"session": "claude:S", "action": act, "round": 1, "mode": "evidence",
                         "findings": [{"finding_id": f"z{i}", "kind": "missing_output",
                                       "path": "report.md"}] if act == "continue" else [],
                         "sent": [f"z{i}"] if act == "continue" else [], "resolved": [],
                         "left_open": []}
            if phase3:
                rev["checks"] = [
                    {"name": "unread", "status": "pass"},
                    {"name": "failed_step", "status": "pass"},
                    {"name": "missing_output", "status": "fail", "failed": 1}
                    if act == "continue" else {"name": "missing_output", "status": "pass"},
                ]
                rev["checks_summary"] = ({"total": 3, "passed": 2, "failed": 1}
                                         if act == "continue" else {"total": 3, "passed": 3, "failed": 0})
                md_b = f"# Vacant delivery note\nTurn {i}\n".encode()
                js_b = json.dumps({"turn": i, "action": act}).encode()
                rev["delivery"] = {
                    "file": "delivery.md",
                    "md_blob": rec.blobs.put_bytes(md_b), "md_bytes": len(md_b),
                    "json_blob": rec.blobs.put_bytes(js_b), "json_bytes": len(js_b),
                }
            rec.append("review", rev)
        i += 1
    return rec.dir


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10000)
    ap.add_argument("--phase3", action="store_true")
    ap.add_argument("--step-start-mode", choices=("default", "every", "none"), default="default")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="vacant-measure-"))
    os.environ["VACANT_HOME"] = str(tmp / "vh")
    os.environ["HOME"] = str(tmp / "home")
    (tmp / "home").mkdir()
    try:
        from vacant_network.trace import decode as D
        from vacant_network.trace import htmlexport as H
        from vacant_network.trace.recorder import Recorder
        t0 = time.perf_counter()
        pdir = synth(args.n, tmp, phase3=args.phase3, step_start_mode=args.step_start_mode)
        gen_s = time.perf_counter() - t0
        vols = D.volume_paths(pdir)
        disk = sum(p.stat().st_size for p in vols)
        lines, info = D.read_chain(pdir)
        raw = sum(len(ln.raw) + 1 for ln in lines)
        t0 = time.perf_counter()
        d = D.decode_project(pdir)
        dec_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        D.verify_lines(lines, info)
        ver_s = time.perf_counter() - t0
        from vacant_network.intake import keys
        t0 = time.perf_counter()
        ok, why = Recorder(tmp / "ws").verify(keys.Trust.load())
        rec_ver_s = time.perf_counter() - t0
        html = H.render_html(d)
        t0 = time.perf_counter()
        d2 = D.decode_project(pdir, include_raw=False)
        html_noraw = H.render_html(d2)
        noraw_s = time.perf_counter() - t0
        types: dict[str, int] = {}
        for ln in lines:
            if ln.entry:
                types[ln.entry.type] = types.get(ln.entry.type, 0) + 1
        out = {
            "entries": len(lines), "volumes": len(vols), "types": types,
            "bytes_on_disk": disk, "bytes_uncompressed": raw,
            "bytes_per_entry_uncompressed": round(raw / len(lines), 1),
            "bytes_per_entry_on_disk": round(disk / len(lines), 1),
            "generate_s": round(gen_s, 2), "decode_s": round(dec_s, 3),
            "verify_chain_decoder_s": round(ver_s, 3),
            "verify_chain_recorder_s": round(rec_ver_s, 3), "recorder_verify_ok": ok,
            "html_bytes": len(html.encode()), "html_bytes_without_raw_lines": len(html_noraw.encode()),
            "decode_plus_html_without_raw_s": round(noraw_s, 3),
            "turns": len(d["turns"]), "verify_ok": d["verify"]["ok"],
        }
        s = json.dumps(out, ensure_ascii=False, indent=1)
        if args.out:
            pathlib.Path(args.out).write_text(s + "\n", encoding="utf-8")
        print(s)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
