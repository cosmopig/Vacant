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


def synth(n: int, base: pathlib.Path) -> pathlib.Path:
    """n 筆（含維護事件）：每 50 步一個使用者要求＋一次驗收（交替退回／放行），每 5 步一個子 agent 步。"""
    from vacant_network.intake import keys
    from vacant_network.trace.recorder import Actor, Recorder
    keys.init_local()
    ws = base / "ws"
    ws.mkdir()
    rec = Recorder(ws)
    main, child = Actor("claude", "S"), Actor("claude", "S", agent="a1", agent_type="Explore")
    i = 0
    while True:
        k = len(rec.events()) if i % 500 == 0 else None
        if k is not None and k >= n:
            break
        if i % 50 == 0:
            rec.prompt(f"request {i}: update the files and run the tests", session="S")
        who = child if i % 5 == 4 else main
        tool, inp = (("Bash", {"command": f"python3 -m pytest -q tests/t{i % 9}.py"}) if i % 3 == 0 else
                     ("Read", {"file_path": str(ws / f"f{i % 11}.txt")}) if i % 3 == 1 else
                     ("Write", {"file_path": str(ws / f"f{i % 11}.txt"), "content": f"v{i}"}))
        rec.pre(f"t{i}", who, tool, inp)
        if tool == "Write":
            (ws / f"f{i % 11}.txt").write_text(f"v{i}\n")
        rec.post(f"t{i}", who, tool, inp, {"stdout": "ok"})
        if i % 50 == 49:
            act = "continue" if (i // 50) % 2 == 0 else "allow"
            rec.append("review", {"session": "claude:S", "action": act, "round": 1, "mode": "evidence",
                                  "findings": [{"finding_id": f"z{i}", "kind": "missing_output",
                                                "path": "report.md"}] if act == "continue" else [],
                                  "sent": [f"z{i}"] if act == "continue" else [], "resolved": [],
                                  "left_open": []})
        i += 1
    return rec.dir


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10000)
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
        pdir = synth(args.n, tmp)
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
