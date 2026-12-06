#!/usr/bin/env python3
"""measure_record_size — 唯讀量測 repo 內現有 Vacant 紀錄樣本的體積。

只讀取、不寫回、不呼叫模型、不連網、不驗章（驗章需要簽章者清單 trust.json，樣本裡沒有）。
輸出 JSON 到 stdout（或 `--out FILE`；這是唯一會寫的檔，且只在明示時）。

認得的樣本（依內容判斷，不依副檔名猜）：
  - trace       簽章病歷鏈（`chain.ndjson`／`chain-NNNNNN.ndjson[.gz]`，首行 type=trace_genesis）
  - ledger      任務帳本（首行 type=ledger_genesis）
  - receipts    vrun／實驗收據鏈（`receipts_*.ndjson`，logbook 格式但無上述創世型別）
  - hashed      只留雜湊的匯出鏈（每行有 payload_sha256、沒有 payload）
  - wire_index  possess／vrun 的模型通道索引（`index.jsonl`，未簽章）
其他 ndjson 不計。路徑一律輸出成相對於 repo 根目錄；不輸出任何紀錄內容的值，只輸出位元組數與型別名。

用法：
  python3 tools/research/measure_record_size.py [--root DIR ...] [--out FILE]
預設 root：tests/data、ops/eval、ops/accountability、ops/intake、ops/redo、runs、examples、docs。
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import pathlib
import re
import statistics
import sys
from collections import defaultdict
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[2]
#: 病歷鏈的活動卷與封印卷（封印卷首行不是 trace_genesis，只能靠檔名認）
TRACE_VOLUME = re.compile(r"^chain(-\d{6})?\.ndjson(\.gz)?$")
PLATFORMS = ("claude", "codex", "opencode", "pi")
DEFAULT_ROOTS = ("tests/data", "ops/eval", "ops/accountability", "ops/intake", "ops/redo", "runs",
                 "examples", "docs")
#: logbook 每筆的固定欄位（不含 payload）：stream_id／prev_hash 各 64 hex、sig 128 hex 等
ENVELOPE_KEYS = ("stream_id", "branch_id", "seq", "prev_hash", "ts_ms", "type", "sig")
BLOB_KEYS = ("input_blob", "output_blob", "text_blob", "payload_blob", "writes_blob",
             "reads_blob", "changes_blob", "sha256", "pre_index", "post_index", "final_index")


def _rel(p: pathlib.Path) -> str:
    try:
        return str(p.resolve().relative_to(REPO))
    except ValueError:
        return p.name


def _read(p: pathlib.Path) -> bytes:
    if p.name.endswith(".gz"):
        with gzip.open(p, "rb") as f:
            return f.read()
    return p.read_bytes()


def _lines(data: bytes) -> list[bytes]:
    return [x for x in data.split(b"\n") if x.strip()]


def _stats(xs: list[int]) -> dict[str, Any]:
    if not xs:
        return {"n": 0}
    xs = sorted(xs)
    return {"n": len(xs), "sum": sum(xs), "min": xs[0], "median": statistics.median(xs),
            "p95": xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))], "max": xs[-1],
            "mean": round(sum(xs) / len(xs), 1)}


def classify(p: pathlib.Path, first: dict[str, Any]) -> str | None:
    if p.name == "index.jsonl":
        return "wire_index"
    if "payload_sha256" in first and "payload" not in first:
        return "hashed"
    t = first.get("type")
    if t == "trace_genesis" or TRACE_VOLUME.match(p.name):
        return "trace"
    if t == "ledger_genesis":
        return "ledger"
    if all(k in first for k in ("stream_id", "prev_hash", "sig", "payload")):
        return "receipts"
    return None


def _dir_bytes(d: pathlib.Path) -> tuple[int, int]:
    n = b = 0
    for q in d.rglob("*"):
        if q.is_file():
            n += 1
            b += q.stat().st_size
    return n, b


def measure_file(p: pathlib.Path) -> dict[str, Any] | None:
    try:
        raw_disk = p.stat().st_size
        data = _read(p)
    except (OSError, EOFError):
        return None
    lines = _lines(data)
    if not lines:
        return None
    try:
        first = json.loads(lines[0])
    except ValueError:
        return None
    if not isinstance(first, dict):
        return None
    kind = classify(p, first)
    if kind is None:
        return None
    per_type: dict[str, list[int]] = defaultdict(list)
    payload_bytes = envelope_bytes = malformed = 0
    blob_refs: set[str] = set()
    sessions: dict[str, int] = defaultdict(int)
    for ln in lines:
        size = len(ln) + 1
        try:
            d = json.loads(ln)
        except ValueError:
            malformed += 1
            continue
        if not isinstance(d, dict):
            malformed += 1
            continue
        t = str(d.get("type") or d.get("status") or d.get("wire") or "?") \
            if kind != "wire_index" else "wire_call"
        per_type[t].append(size)
        if kind in ("trace", "ledger", "receipts"):
            pl = d.get("payload")
            pb = len(json.dumps(pl, sort_keys=True, separators=(",", ":"),
                                ensure_ascii=False).encode())
            payload_bytes += pb
            envelope_bytes += size - pb
            if isinstance(pl, dict):
                for k in BLOB_KEYS:
                    v = pl.get(k)
                    if isinstance(v, str) and len(v) == 64:
                        blob_refs.add(v)
                for k in ("reads", "writes", "changes"):
                    for it in pl.get(k) or []:
                        if isinstance(it, dict):
                            for kk in ("blob", "before", "after"):
                                v = it.get(kk)
                                if isinstance(v, str) and len(v) == 64:
                                    blob_refs.add(v)
                a = pl.get("actor") if isinstance(pl.get("actor"), dict) else {}
                s = a.get("session") or pl.get("session")
                if isinstance(s, str) and s and kind == "trace":
                    # review／nudge 的 session 帶「平台:」前綴，step／prompt 沒有：去掉後才同組
                    s = s.split(":", 1)[1] if ":" in s and s.split(":", 1)[0] in PLATFORMS else s
                    sessions[f"{s}\x00{a.get('agent') or pl.get('agent') or 'main'}"] += size
    out: dict[str, Any] = {
        "path": _rel(p), "kind": kind, "disk_bytes": raw_disk, "logical_bytes": len(data),
        "entries": len(lines), "malformed": malformed,
        "per_type": {k: _stats(v) for k, v in sorted(per_type.items())},
    }
    if kind in ("trace", "ledger", "receipts"):
        out["payload_bytes"] = payload_bytes
        out["envelope_bytes"] = envelope_bytes
        out["blob_refs_distinct"] = len(blob_refs)
    if kind == "trace":
        out["per_actor_session_bytes"] = _stats(list(sessions.values()))
        objs = None
        for cand in (p.parent / "objects", p.parent.parent.parent / "objects"):
            if cand.is_dir():
                objs = cand
                break
        if objs is not None:
            n, b = _dir_bytes(objs)
            present = sum(1 for s in blob_refs if (objs / s[:2] / s).is_file()
                          or (objs / s).is_file())
            out["objects"] = {"path": _rel(objs), "files": n, "bytes": b,
                              "referenced_present": present,
                              "referenced_total": len(blob_refs)}
        else:
            out["objects"] = None
        sib = {}
        for name in ("state.json", "head.json", "delivery.json", "delivery.md", "perf.jsonl"):
            q = p.parent / name
            if q.is_file():
                sib[name] = q.stat().st_size
        out["sidecar_bytes"] = sib
    return out


def _candidates(root: pathlib.Path):
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in (".git", ".venv", "node_modules", "__pycache__")]
        for f in fn:
            if f.endswith((".ndjson", ".ndjson.gz")) or f == "index.jsonl":
                yield pathlib.Path(dp) / f


def summarize(files: list[dict[str, Any]]) -> dict[str, Any]:
    by_kind: dict[str, dict[str, Any]] = {}
    for kind in sorted({f["kind"] for f in files}):
        fs = [f for f in files if f["kind"] == kind]
        per_type: dict[str, list[int]] = defaultdict(list)
        # 把逐檔的 per_type 統計還原成「每筆位元組」的合併統計需要原始數列；這裡用 sum/n 合併
        sums: dict[str, int] = defaultdict(int)
        ns: dict[str, int] = defaultdict(int)
        maxs: dict[str, int] = defaultdict(int)
        for f in fs:
            for t, s in f["per_type"].items():
                if s.get("n"):
                    sums[t] += s["sum"]
                    ns[t] += s["n"]
                    maxs[t] = max(maxs[t], s["max"])
                    per_type[t].append(s["median"])
        total_logical = sum(f["logical_bytes"] for f in fs)
        k: dict[str, Any] = {
            "files": len(fs), "entries": sum(f["entries"] for f in fs),
            "disk_bytes": sum(f["disk_bytes"] for f in fs), "logical_bytes": total_logical,
            "per_file_bytes": _stats([f["logical_bytes"] for f in fs]),
            "per_file_entries": _stats([f["entries"] for f in fs]),
            "per_type": {t: {"n": ns[t], "sum": sums[t],
                             "mean": round(sums[t] / ns[t], 1),
                             "max": maxs[t],
                             "share_of_bytes": {"num": sums[t], "den": total_logical}}
                         for t in sorted(ns)},
        }
        if kind in ("trace", "ledger", "receipts"):
            k["payload_bytes"] = sum(f.get("payload_bytes", 0) for f in fs)
            k["envelope_bytes"] = sum(f.get("envelope_bytes", 0) for f in fs)
            k["envelope_share"] = {"num": k["envelope_bytes"], "den": total_logical}
        if kind == "trace":
            with_obj = [f for f in fs if f.get("objects")]
            k["chains_with_objects_dir"] = {"num": len(with_obj), "den": len(fs)}
            # 同一專案的多個卷共用一個 objects/：依路徑只算一次
            stores = {f["objects"]["path"]: f["objects"]["bytes"] for f in with_obj}
            k["objects_bytes"] = sum(stores.values()) if with_obj else None
            k["referenced_objects_present"] = (
                {"num": sum(f["objects"]["referenced_present"] for f in with_obj),
                 "den": sum(f["objects"]["referenced_total"] for f in with_obj)}
                if with_obj else None)
            if not with_obj or not k["objects_bytes"]:
                k["blob_vs_chain"] = "無樣本，無法計算（樣本未附 objects/ 版本庫內容）"
        by_kind[kind] = k
    return by_kind


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", action="append", help="要掃的目錄（可重複；預設見檔頭）")
    ap.add_argument("--out", help="把 JSON 寫到這個檔（預設 stdout）")
    ap.add_argument("--no-files", action="store_true", help="輸出不含逐檔明細")
    a = ap.parse_args(argv)
    roots = [pathlib.Path(r) if pathlib.Path(r).is_absolute() else REPO / r
             for r in (a.root or DEFAULT_ROOTS)]
    files = []
    for r in roots:
        if r.is_dir():
            for p in sorted(_candidates(r)):
                m = measure_file(p)
                if m is not None:
                    files.append(m)
    res: dict[str, Any] = {
        "schema": "vacant-record-size/1",
        "roots": [_rel(r) for r in roots if r.is_dir()],
        "note": "唯讀量測；位元組數為 UTF-8 行長＋換行。比率以 {num, den} 呈現。"
                "沒有出現在 by_kind 的紀錄種類＝repo 內無樣本。",
        "by_kind": summarize(files) if files else "無樣本，無法計算",
    }
    if not a.no_files:
        res["files"] = files
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.out:
        pathlib.Path(a.out).write_text(text + "\n", encoding="utf-8")
    else:
        sys.stdout.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
