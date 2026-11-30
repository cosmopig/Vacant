#!/usr/bin/env python3
"""唯讀分析 A：Vacant 病歷鏈與 agent 原始轉錄的體積對照（2026-11-30）。

只量位元組、筆數與事件類型計數；不把任何歸檔檔案內容寫進輸出。歸檔根部只由
``${D2_PRIVATE}`` 與 ``~`` 組出；輸出中的來源只保留本檔固定的通用類別標籤。

抽樣規則（先寫死，不做事後挑選）：
  1. 列舉下列已指定批次的所有候選嘗試；這是普查，不是隨機抽樣，也不設上限。
     - 私有區的 repairformal_w0*_q9_*、expTc_drafts_q9_*、expTc_fb_q9_*、
       repairpilot_q9_*、cweb12b_q12_*（cells/<set>/<rep>/<arm>/）
     - 私有區的 r4main_*、r3h3 的 cells/<set>/c0/
     - ~/dev/ops/redo_runs/rfh4_local 與 smoke_rfh4_1003 的 H/attempt_*/
  2. 路徑任何一部分像複製批（repairrepl*、realrev_repl*）就不碰。
  3. 一個候選要有唯一一個 trace project，且有 sessions/*.jsonl（若無則 agent_stdout.log）
     才列入。step 事件的鏈，鏈上 session id 必須與 session 檔名／檔頭可辨識的 id 相交；
     對不上就排除。沒有 step 事件的鏈無法用 session id 對帳，只保留目錄結構配對並分開報。
  4. 主分析組＝至少一筆 chain ``step`` 事件且 session id 對得上的嘗試；零 step 鏈只作
     對照，不混入每步位元組與主成長分析。

執行：
    python3 ops/redo/audit/record_size_20261130/measure.py
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timezone
from typing import Any, Iterable

HERE = pathlib.Path(__file__).resolve().parent
OUT_JSON = HERE / "record_size.json"
OUT_MD = HERE / "RECORD_SIZE.md"

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
                     r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
TOOL_ITEM_TYPES = {"toolCall", "tool_call", "tool_use"}
TOOL_LIST_KEYS = ("tool_calls", "toolCalls")
STEP_BINS = ((1, 10, "1-10"), (11, 30, "11-30"), (31, 100, "31-100"), (101, None, ">100"))

# label 是輸出用的通用類別；batch_glob/cell_glob 只是列舉歸檔的技術規則，不進輸出。
PRIVATE_SPECS = [
    {"label": "web_formal_repair_c0", "batch_glob": "repairformal_w0*_q9_*", "cell_glob": "*/*/*"},
    {"label": "exam_draft_c0", "batch_glob": "expTc_drafts_q9_*", "cell_glob": "*/*/*"},
    {"label": "exam_feedback_c0", "batch_glob": "expTc_fb_q9_*", "cell_glob": "*/*/*"},
    {"label": "web_repair_pilot_c0", "batch_glob": "repairpilot_q9_*", "cell_glob": "*/*/*"},
    {"label": "web_multi_c0", "batch_glob": "cweb12b_q12_*", "cell_glob": "*/*/*"},
    {"label": "rounds_main_c0", "batch_glob": "r4main_*", "cell_glob": "*/c0"},
    {"label": "rounds_small_c0", "batch_glob": "r3h3", "cell_glob": "*/c0"},
]
RFH4_SPECS = [
    {"label": "rfh4_H", "rel": ("dev", "ops", "redo_runs", "rfh4_local", "cells")},
    {"label": "rfh4_smoke_H", "rel": ("dev", "ops", "redo_runs", "smoke_rfh4_1003", "cells")},
]
FORBIDDEN_PARTS = ("repairrepl", "realrev_repl")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def forbidden_path(path: pathlib.Path) -> bool:
    low = [part.lower() for part in path.parts]
    return any(any(part.startswith(bad) for bad in FORBIDDEN_PARTS) for part in low)


def ratio(num: int | float, den: int | float) -> float | None:
    return float(num) / float(den) if den else None


def percentile(xs: Iterable[float | int], q: float) -> float | None:
    """線性內插百分位（numpy type-7 的口徑；只做描述）。"""
    vals = sorted(float(x) for x in xs)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = (len(vals) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(vals) - 1)
    frac = pos - lo
    return vals[lo] * (1.0 - frac) + vals[hi] * frac


def summarize(xs: Iterable[float | int | None]) -> dict[str, Any]:
    vals = [float(x) for x in xs if x is not None]
    if not vals:
        return {"n": 0, "q1": None, "median": None, "q3": None, "min": None, "max": None, "mean": None}
    return {
        "n": len(vals),
        "q1": percentile(vals, 0.25),
        "median": percentile(vals, 0.5),
        "q3": percentile(vals, 0.75),
        "min": min(vals),
        "max": max(vals),
        "mean": sum(vals) / len(vals),
    }


def linear_fit(xs: Iterable[float | int], ys: Iterable[float | int]) -> dict[str, Any]:
    """y = intercept + slope*x 的描述性最小平方擬合與 R²；不做檢定。"""
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys)]
    n = len(pairs)
    if n < 2:
        return {"n": n, "slope": None, "intercept": None, "r2": None}
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    sxx = sum((x - mx) ** 2 for x, _ in pairs)
    syy = sum((y - my) ** 2 for _, y in pairs)
    if sxx == 0 or syy == 0:
        return {"n": n, "slope": None, "intercept": None, "r2": None}
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    slope = sxy / sxx
    intercept = my - slope * mx
    ssres = sum((y - (intercept + slope * x)) ** 2 for x, y in pairs)
    return {"n": n, "slope": slope, "intercept": intercept, "r2": 1.0 - ssres / syy}


def volume_num(name: str) -> int | None:
    if not name.startswith("chain-"):
        return None
    for suffix in (".ndjson.gz", ".ndjson"):
        if name.endswith(suffix):
            stem = name[len("chain-"):-len(suffix)]
            return int(stem) if stem.isdigit() else None
    return None


def read_volume(path: pathlib.Path) -> bytes:
    if path.name.endswith(".gz"):
        with gzip.open(path, "rb") as fh:
            return fh.read()
    return path.read_bytes()


def session_tokens(value: Any) -> set[str]:
    if not isinstance(value, str) or not value:
        return set()
    out = {value}
    out.update(m.group(0).lower() for m in UUID_RE.finditer(value))
    return out


def iter_chain_event_bytes(project_dir: pathlib.Path) -> tuple[list[tuple[str, bytes]], dict[str, int]]:
    """回傳 (來源類別, 未壓縮位元組) 序列與封印卷體積計數。解析時同號卷取明文優先。"""
    active = project_dir / "chain.ndjson"
    sealed_files = [p for p in project_dir.iterdir() if p.is_file() and volume_num(p.name) is not None]
    by_num: dict[int, list[pathlib.Path]] = collections.defaultdict(list)
    for p in sealed_files:
        by_num[volume_num(p.name)].append(p)  # type: ignore[index]

    preferred: list[pathlib.Path] = []
    for num in sorted(by_num):
        choices = by_num[num]
        plain = [p for p in choices if not p.name.endswith(".gz")]
        preferred.append(sorted(plain or choices)[0])

    chunks: list[tuple[str, bytes]] = []
    sealed_disk = 0
    sealed_uncompressed = 0
    for p in preferred:
        raw = read_volume(p)
        chunks.append((f"sealed:{numstr(p.name)}", raw))
        sealed_uncompressed += len(raw)
    # 磁碟位元組按實際存在的封印檔全部計（正常一卷一檔；半殘重複另列 file 數）。
    for p in sealed_files:
        sealed_disk += p.stat().st_size
    if active.is_file():
        chunks.append(("active", active.read_bytes()))
    meta = {
        "sealed_volume_count": len(preferred),
        "sealed_volume_files": len(sealed_files),
        "sealed_volume_disk_bytes": sealed_disk,
        "sealed_volume_uncompressed_bytes": sealed_uncompressed,
    }
    return chunks, meta


def numstr(name: str) -> str:
    n = volume_num(name)
    return f"{n:06d}" if n is not None else "unknown"


def measure_chain(project_dir: pathlib.Path) -> dict[str, Any]:
    chunks, meta = iter_chain_event_bytes(project_dir)
    event_types: collections.Counter[str] = collections.Counter()
    sessions: set[str] = set()
    lines = 0
    events = 0
    malformed = 0
    logical_bytes = 0
    for _kind, raw in chunks:
        logical_bytes += len(raw)
        for line in raw.splitlines():
            if not line.strip():
                continue
            lines += 1
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                malformed += 1
                continue
            events += 1
            etype = str(obj.get("type"))
            event_types[etype] += 1
            payload = obj.get("payload")
            if isinstance(payload, dict):
                actor = payload.get("actor")
                if isinstance(actor, dict):
                    sessions.update(session_tokens(actor.get("session")))
                sessions.update(session_tokens(payload.get("session")))

    active = project_dir / "chain.ndjson"
    active_bytes = active.stat().st_size if active.is_file() else 0
    chain_disk = active_bytes + meta["sealed_volume_disk_bytes"]
    chain_logical = active_bytes + meta["sealed_volume_uncompressed_bytes"]

    # objects/ 是這個 trace home 的內容定址庫。候選規則要求 trace home 只有一個 project，
    # 所以整庫可以歸給這次嘗試；否則候選會在 measure_attempt 之前被排除。
    trace_home = project_dir.parent.parent
    objects_root = trace_home / "objects"
    object_count = 0
    object_bytes = 0
    if objects_root.is_dir():
        for dirpath, _dirs, files in os.walk(objects_root, followlinks=False):
            for name in files:
                p = pathlib.Path(dirpath) / name
                try:
                    if not p.is_file():
                        continue
                    object_count += 1
                    object_bytes += p.stat().st_size
                except OSError:
                    continue

    return {
        **meta,
        "chain_active_bytes": active_bytes,
        "chain_disk_bytes": chain_disk,
        "chain_logical_bytes": chain_logical,
        "chain_parse_logical_bytes": logical_bytes,
        "chain_lines": lines,
        "chain_events": events,
        "chain_malformed_lines": malformed,
        "chain_event_types": dict(sorted(event_types.items())),
        "chain_step_events": int(event_types.get("step", 0)),
        "objects_count": object_count,
        "objects_bytes": object_bytes,
        "chain_plus_objects_disk_bytes": chain_disk + object_bytes,
        "chain_plus_objects_logical_bytes": chain_logical + object_bytes,
        "_chain_sessions": sessions,
    }


def tool_calls_in_message(message: dict[str, Any]) -> int:
    """數 assistant message 裡明確的工具呼叫項；toolResult 不算新的一次呼叫。"""
    count = 0
    content = message.get("content")
    if isinstance(content, list):
        count += sum(1 for item in content if isinstance(item, dict) and item.get("type") in TOOL_ITEM_TYPES)
    elif isinstance(content, dict) and content.get("type") in TOOL_ITEM_TYPES:
        count += 1
    for key in TOOL_LIST_KEYS:
        rows = message.get(key)
        if isinstance(rows, list):
            count += sum(1 for item in rows if isinstance(item, dict))
        elif isinstance(rows, dict):
            count += 1
    return count


def filename_session_tokens(path: pathlib.Path) -> set[str]:
    out = set()
    for part in re.split(r"[_\W]+", path.stem):
        if UUID_RE.fullmatch(part):
            out.add(part.lower())
    m = UUID_RE.search(path.stem)
    if m:
        out.add(m.group(0).lower())
    return out


def measure_transcript(files: list[pathlib.Path], *, kind: str) -> dict[str, Any]:
    total_bytes = 0
    lines = 0
    malformed = 0
    tool_calls = 0
    file_sessions: set[str] = set()
    content_sessions: set[str] = set()
    for path in files:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        total_bytes += len(data)
        file_sessions.update(filename_session_tokens(path))
        for line in data.splitlines():
            if not line.strip():
                continue
            lines += 1
            try:
                obj = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                malformed += 1
                continue
            message = obj.get("message") if isinstance(obj, dict) else None
            if isinstance(message, dict):
                if message.get("role") in (None, "assistant"):
                    tool_calls += tool_calls_in_message(message)
                for key in ("sessionId", "session_id", "id"):
                    content_sessions.update(x.lower() for x in session_tokens(message.get(key)) if UUID_RE.fullmatch(x))
            elif isinstance(obj, dict) and obj.get("type") in TOOL_ITEM_TYPES:
                tool_calls += 1
            if isinstance(obj, dict):
                for key in ("sessionId", "session_id"):
                    content_sessions.update(x.lower() for x in session_tokens(obj.get(key)) if UUID_RE.fullmatch(x))
    sessions = file_sessions or content_sessions
    return {
        "transcript_kind": kind,
        "transcript_files": len(files),
        "transcript_bytes": total_bytes,
        "transcript_lines": lines,
        "transcript_malformed_lines": malformed,
        "transcript_tool_calls": tool_calls,
        "transcript_session_count": len(sessions),
        "_transcript_sessions": sessions,
    }


def private_candidates(d2: pathlib.Path) -> Iterable[dict[str, Any]]:
    for spec in PRIVATE_SPECS:
        for batch in sorted(d2.glob(spec["batch_glob"])):
            cells = batch / "cells"
            if not cells.is_dir():
                continue
            for cell in sorted(cells.glob(spec["cell_glob"])):
                if forbidden_path(cell):
                    continue
                yield {
                    "source_label": spec["label"],
                    "trace_home": cell / "snapshot" / "vh" / "trace",
                    "sessions_dir": cell / "run" / "sessions",
                    "stdout": cell / "run" / "agent_stdout.log",
                    "sort_key": str(cell),
                }


def rfh4_candidates() -> Iterable[dict[str, Any]]:
    home = pathlib.Path.home()
    for spec in RFH4_SPECS:
        base = home.joinpath(*spec["rel"])
        if not base.is_dir():
            continue
        for attempt in sorted(base.glob("*/*/H/attempt_*")):
            if forbidden_path(attempt):
                continue
            yield {
                "source_label": spec["label"],
                "trace_home": attempt / "logs" / "vacant-home" / "trace",
                "sessions_dir": attempt / "logs" / "sessions",
                "stdout": attempt / "logs" / "agent_stdout.log",
                "sort_key": str(attempt),
            }


def measure_attempt(candidate: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    trace_home = candidate["trace_home"]
    projects_root = trace_home / "projects"
    if not projects_root.is_dir():
        return None, "missing_trace_projects"
    try:
        project_dirs = sorted(p for p in projects_root.iterdir() if p.is_dir())
    except OSError:
        return None, "unreadable_trace_projects"
    if len(project_dirs) != 1:
        return None, "not_exactly_one_project"

    sessions_dir = candidate["sessions_dir"]
    session_files = sorted(sessions_dir.glob("*.jsonl")) if sessions_dir.is_dir() else []
    if session_files:
        transcript = measure_transcript(session_files, kind="session_jsonl")
    elif candidate["stdout"].is_file():
        transcript = measure_transcript([candidate["stdout"]], kind="agent_stdout_log")
    else:
        return None, "missing_transcript"
    if transcript["transcript_bytes"] <= 0:
        return None, "empty_transcript"

    chain = measure_chain(project_dirs[0])
    shared = set(chain["_chain_sessions"]) & set(transcript["_transcript_sessions"])
    step_positive = int(chain["chain_step_events"]) > 0
    if step_positive and not shared:
        return None, "session_id_unconfirmed"

    row = {
        "source_label": candidate["source_label"],
        "cohort": "step_chain" if step_positive else "zero_step_chain",
        "pairing_basis": "session_id" if shared else "directory_structure_only",
        "chain_session_count": len(chain["_chain_sessions"]),
    }
    for key in sorted(chain):
        if not key.startswith("_"):
            row[key] = chain[key]
    for key in sorted(transcript):
        if not key.startswith("_"):
            row[key] = transcript[key]
    row.update({
        "session_id_match": bool(shared),
        "chain_to_transcript_ratio": ratio(row["chain_disk_bytes"], row["transcript_bytes"]),
        "chain_plus_objects_to_transcript_ratio": ratio(row["chain_plus_objects_disk_bytes"], row["transcript_bytes"]),
        "chain_logical_to_transcript_ratio": ratio(row["chain_logical_bytes"], row["transcript_bytes"]),
        "chain_plus_objects_logical_to_transcript_ratio": ratio(row["chain_plus_objects_logical_bytes"], row["transcript_bytes"]),
        "chain_bytes_per_step": ratio(row["chain_disk_bytes"], row["chain_step_events"]),
        "chain_plus_objects_bytes_per_step": ratio(row["chain_plus_objects_disk_bytes"], row["chain_step_events"]),
        "chain_logical_bytes_per_step": ratio(row["chain_logical_bytes"], row["chain_step_events"]),
        "transcript_bytes_per_tool_call": ratio(row["transcript_bytes"], row["transcript_tool_calls"]),
        "step_count_delta_chain_minus_transcript": row["chain_step_events"] - row["transcript_tool_calls"],
    })
    return row, None


def collect_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    d2s = os.environ.get("D2_PRIVATE")
    candidates: list[dict[str, Any]] = []
    missing_roots: list[str] = []
    if d2s:
        d2 = pathlib.Path(d2s).expanduser()
        if d2.is_dir():
            candidates.extend(private_candidates(d2))
        else:
            missing_roots.append("D2_PRIVATE")
    else:
        missing_roots.append("D2_PRIVATE_unset")
    candidates.extend(rfh4_candidates())
    candidates.sort(key=lambda c: c["sort_key"])

    rows: list[dict[str, Any]] = []
    exclusions: collections.Counter[str] = collections.Counter()
    for cand in candidates:
        row, why = measure_attempt(cand)
        if row is None:
            exclusions[why or "unknown"] += 1
        else:
            rows.append(row)
    for i, row in enumerate(rows, 1):
        row["sample_id"] = f"a{i:04d}"
    inventory = {
        "candidate_attempts_seen": len(candidates),
        "eligible_attempts": len(rows),
        "excluded": dict(sorted(exclusions.items())),
        "missing_roots": missing_roots,
    }
    return rows, inventory


def rows_by_cohort(rows: list[dict[str, Any]], cohort: str) -> list[dict[str, Any]]:
    return [r for r in rows if r["cohort"] == cohort]


def group_table(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for lo, hi, label in STEP_BINS:
        sel = [r for r in rows if r["transcript_tool_calls"] >= lo and (hi is None or r["transcript_tool_calls"] <= hi)]
        out.append({
            "step_bin": label,
            "n": len(sel),
            "transcript_tool_calls": summarize(r["transcript_tool_calls"] for r in sel),
            "chain_disk_bytes": summarize(r["chain_disk_bytes"] for r in sel),
            "chain_plus_objects_disk_bytes": summarize(r["chain_plus_objects_disk_bytes"] for r in sel),
            "transcript_bytes": summarize(r["transcript_bytes"] for r in sel),
            "chain_to_transcript_ratio": summarize(r["chain_to_transcript_ratio"] for r in sel),
            "chain_plus_objects_to_transcript_ratio": summarize(r["chain_plus_objects_to_transcript_ratio"] for r in sel),
            "chain_bytes_per_step": summarize(r["chain_bytes_per_step"] for r in sel),
        })
    return out


def fit_block(rows: list[dict[str, Any]]) -> dict[str, Any]:
    xs = [r["transcript_tool_calls"] for r in rows]
    return {
        "x": "transcript_tool_calls",
        "chain_disk_bytes": linear_fit(xs, [r["chain_disk_bytes"] for r in rows]),
        "chain_plus_objects_disk_bytes": linear_fit(xs, [r["chain_plus_objects_disk_bytes"] for r in rows]),
        "transcript_bytes": linear_fit(xs, [r["transcript_bytes"] for r in rows]),
    }


def agg_subset(sel: list[dict[str, Any]]) -> dict[str, Any]:
    event_types: collections.Counter[str] = collections.Counter()
    for r in sel:
        event_types.update(r["chain_event_types"])
    delta_hist = collections.Counter(str(r["step_count_delta_chain_minus_transcript"]) for r in sel)
    return {
        "n": len(sel),
        "sources": dict(sorted(collections.Counter(r["source_label"] for r in sel).items())),
        "totals": {
            "chain_disk_bytes": sum(r["chain_disk_bytes"] for r in sel),
            "chain_logical_bytes": sum(r["chain_logical_bytes"] for r in sel),
            "objects_bytes": sum(r["objects_bytes"] for r in sel),
            "chain_plus_objects_disk_bytes": sum(r["chain_plus_objects_disk_bytes"] for r in sel),
            "transcript_bytes": sum(r["transcript_bytes"] for r in sel),
            "chain_events": sum(r["chain_events"] for r in sel),
            "chain_step_events": sum(r["chain_step_events"] for r in sel),
            "transcript_tool_calls": sum(r["transcript_tool_calls"] for r in sel),
            "objects_count": sum(r["objects_count"] for r in sel),
        },
        "event_types_total": dict(sorted(event_types.items())),
        "ratio_summaries": {
            "chain_to_transcript": summarize(r["chain_to_transcript_ratio"] for r in sel),
            "chain_plus_objects_to_transcript": summarize(r["chain_plus_objects_to_transcript_ratio"] for r in sel),
            "chain_logical_to_transcript": summarize(r["chain_logical_to_transcript_ratio"] for r in sel),
            "chain_plus_objects_logical_to_transcript": summarize(r["chain_plus_objects_logical_to_transcript_ratio"] for r in sel),
        },
        "per_step_summaries": {
            "chain_bytes_per_step": summarize(r["chain_bytes_per_step"] for r in sel),
            "chain_plus_objects_bytes_per_step": summarize(r["chain_plus_objects_bytes_per_step"] for r in sel),
            "transcript_bytes_per_tool_call": summarize(r["transcript_bytes_per_tool_call"] for r in sel),
        },
        "step_count_agreement": {
            "exact_n": sum(1 for r in sel if r["step_count_delta_chain_minus_transcript"] == 0),
            "chain_minus_transcript_histogram": dict(sorted(delta_hist.items(), key=lambda kv: int(kv[0]))),
        },
        "groups_by_transcript_tool_calls": group_table(sel),
        "linear_fits_descriptive": fit_block(sel),
    }


RFH4_GROUP_LABELS = {"rfh4_H", "rfh4_smoke_H"}
SOURCE_GROUP_ORDER = ("rfh4_H", "private_web_batches")
SOURCE_GROUP_DISPLAY = {
    "rfh4_H": "rfh4_H（含 rfh4_smoke_H）",
    "private_web_batches": "私有區網頁類批次（非 rfh4 各類別合併）",
}


def source_group(label: str) -> str:
    return "rfh4_H" if label in RFH4_GROUP_LABELS else "private_web_batches"


def ratio_summaries(sel: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "chain_to_transcript": summarize(r["chain_to_transcript_ratio"] for r in sel),
        "chain_plus_objects_to_transcript": summarize(r["chain_plus_objects_to_transcript_ratio"] for r in sel),
        "chain_logical_to_transcript": summarize(r["chain_logical_to_transcript_ratio"] for r in sel),
        "chain_plus_objects_logical_to_transcript": summarize(r["chain_plus_objects_logical_to_transcript_ratio"] for r in sel),
    }


def source_group_aggregates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """交辦方要求的來源分組。每步、分組表與擬合仍只用 step-chain；零 step 鏈
    只進 `all_chain_ratio_summaries` 的對照，不混入每步成本。"""
    out: list[dict[str, Any]] = []
    for key in SOURCE_GROUP_ORDER:
        sel = [r for r in rows if source_group(r["source_label"]) == key]
        primary = rows_by_cohort(sel, "step_chain")
        zero = rows_by_cohort(sel, "zero_step_chain")
        agg = agg_subset(primary)
        out.append({
            "group": key,
            "display": SOURCE_GROUP_DISPLAY[key],
            "n": len(primary),
            "n_chain": len(sel),
            "n_step_chain": len(primary),
            "n_zero_step_chain": len(zero),
            "sources_all": dict(sorted(collections.Counter(r["source_label"] for r in sel).items())),
            "sources_step_chain": dict(sorted(collections.Counter(r["source_label"] for r in primary).items())),
            "sources_zero_step_chain": dict(sorted(collections.Counter(r["source_label"] for r in zero).items())),
            "ratio_summaries": agg["ratio_summaries"],
            "per_step_summaries": agg["per_step_summaries"],
            "totals": agg["totals"],
            "step_count_agreement": agg["step_count_agreement"],
            "groups_by_transcript_tool_calls": agg["groups_by_transcript_tool_calls"],
            "linear_fits_descriptive": agg["linear_fits_descriptive"],
            "all_chain_ratio_summaries": ratio_summaries(sel),
        })
    return out


VACANT_DO_RESTART_FACT = {
    "question": "why archived vacant do restart-mode batches have no trace/projects/*/chain.ndjson",
    "classification_for_missing_chain_file_in_archive": "c",
    "classification_for_missing_per_step_history": "a",
    "evidence_kind": "mixed: archived result metadata directly records successful receipt append and chain_path shape; the reason the file is absent from the tarball is read-code plus archive-metadata inference",
    "summary_zh": "重開模式不是不寫鏈：它把 restart_receipt 寫進 $VACANT_HOME/trace/projects/<project_key>/chain.ndjson。批次只把 VACANT_WORK 指進已歸檔的 logs/vacant-work，沒有設 VACANT_HOME，也沒有把 $VACANT_HOME 收進 run root；tar 只包 run root，所以鏈留在 VM 的預設 $HOME/.vacant 下而未歸檔。另一方面，重開模式的每步掛鉤預設關閉、計畫也沒有 --hooks；即使收回該鏈，通常也只有 restart_receipt，不含逐步 step 病歷。",
    "archive_observation": {
        "e4b_hardpy26": {"p_result_json_n": 130, "receipt_recorded_true": 130},
        "confirm3": {"p_result_json_n": 170, "receipt_recorded_true": 170},
        "smoke_confirm3": {"p_result_json_n": 2, "receipt_recorded_true": 2},
        "recorded_chain_path_shape": "$HOME/.vacant/trace/projects/<project_key>/chain.ndjson",
        "receipt_seq_observed": 2,
    },
    "code_locations": [
        "1d764cc69:vacant_network/adapters/cli.py:47-50 (no contract -> _do_restart; adapters/run.py is the contract path)",
        "1d764cc69:vacant_network/adapters/cli.py:119-164 and 357-358 (restart mode; --hooks off by default; hooks=bool(args.hooks))",
        "1d764cc69:vacant_network/adapters/agents.py:447-464 (pi per-step extension is only added when hooks is true)",
        "1d764cc69:vacant_network/adapters/restart.py:7311-7322 (run_dir under work_root())",
        "1d764cc69:vacant_network/adapters/restart.py:6721-6820 (_record_receipt appends restart_receipt through Recorder)",
        "1d764cc69:vacant_network/trace/recorder.py:116-117 and 288-293 (trace home is state_dir()/trace; chain path under projects/<key>)",
        "1d764cc69:vacant_network/intake/statepaths.py:12-22 (VACANT_HOME default is $HOME/.vacant; VACANT_WORK only changes work_dir)",
        "e1bffb91cee3:ops/redo/redo.py:616-686 (harness expands agent env into logs/workspace and archives only the cell workspace plus logs already under the cell)",
        "e1bffb91cee3:ops/redo/colab/vm_run_batch.sh:187-193 (results tarball is tar -C $RUN_ROOT only)",
    ],
}


def aggregate_rows(rows: list[dict[str, Any]], inventory: dict[str, Any]) -> dict[str, Any]:
    primary = rows_by_cohort(rows, "step_chain")
    zero = rows_by_cohort(rows, "zero_step_chain")

    longest = sorted(rows, key=lambda r: (r["transcript_tool_calls"], r["chain_plus_objects_disk_bytes"]), reverse=True)[:5]
    return {
        "schema": "vacant.record-size/1",
        "generated_at": utc_now(),
        "descriptive_only": True,
        "inventory": inventory,
        "sampling_rule": {
            "type": "fixed_census_of_specified_archives",
            "primary_cohort": "chain_step_events >= 1 and session_id_match",
            "zero_step_chains": "reported separately; not mixed into per-step or primary growth summaries",
            "source_groups": "rfh4_H includes rfh4_smoke_H; private_web_batches merges every other measured source label",
            "forbidden": "paths whose components start with repairrepl or realrev_repl are not touched",
        },
        "step_chain": agg_subset(primary),
        "zero_step_chain": agg_subset(zero),
        "source_groups": source_group_aggregates(rows),
        "vacant_do_restart_archive_fact": VACANT_DO_RESTART_FACT,
        "all_rows": {
            "n": len(rows),
            "sources": dict(sorted(collections.Counter(r["source_label"] for r in rows).items())),
        },
        "longest5_by_transcript_tool_calls": longest,
        "rows": rows,
    }


def fmt(x: float | int | None, digits: int = 2) -> str:
    if x is None:
        return "—"
    if isinstance(x, int):
        return str(x)
    return f"{x:.{digits}f}"


def medq(s: dict[str, Any], digits: int = 2) -> str:
    return f"{fmt(s.get('median'), digits)} [{fmt(s.get('q1'), digits)}, {fmt(s.get('q3'), digits)}]"


def count_text(counts: dict[str, int]) -> str:
    if not counts:
        return "無"
    return "、".join(f"{k} {v}" for k, v in sorted(counts.items()))


def append_source_group_detail(lines: list[str], group: dict[str, Any]) -> None:
    lines += [
        f"### {group['display']}",
        "",
        f"類別 n：step-chain＝{count_text(group['sources_step_chain'])}；zero-step-chain＝{count_text(group['sources_zero_step_chain'])}。",
        "",
        "| 步數 | n | 鏈 bytes median [q1,q3] | 鏈+blob bytes median [q1,q3] | 轉錄 bytes median [q1,q3] | 鏈/轉錄 median [q1,q3] |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g in group["groups_by_transcript_tool_calls"]:
        lines.append(
            f"| {g['step_bin']} | {g['n']} | {medq(g['chain_disk_bytes'], 0)} | "
            f"{medq(g['chain_plus_objects_disk_bytes'], 0)} | {medq(g['transcript_bytes'], 0)} | "
            f"{medq(g['chain_to_transcript_ratio'], 4)} |"
        )
    lines += [
        "",
        "| y | slope bytes/call | intercept bytes | R² | n |",
        "|---|---:|---:|---:|---:|",
    ]
    fits = group["linear_fits_descriptive"]
    for key, label in (("chain_disk_bytes", "chain"), ("chain_plus_objects_disk_bytes", "chain+blob"), ("transcript_bytes", "transcript")):
        f = fits[key]
        lines.append(f"| {label} | {fmt(f['slope'], 1)} | {fmt(f['intercept'], 1)} | {fmt(f['r2'], 4)} | {f['n']} |")
    lines.append("")


def render_markdown(result: dict[str, Any]) -> str:
    primary = result["step_chain"]
    zero = result["zero_step_chain"]
    inv = result["inventory"]
    lines: list[str] = []
    lines += [
        "# 唯讀分析 A：Vacant 病歷鏈 vs agent 原始轉錄體積",
        "",
        "**這是描述性量測，不做統計檢定。** 本檔只含計數、位元組、比例與事件類型計數；不含題目、答案、實體名、檔案內容、私有目錄名或家目錄路徑。",
        "",
        "## 抽樣規則（先寫死）",
        "",
        "不是隨機抽樣：對交辦方指定的歸檔族做固定普查。候選必須有唯一 trace project 與 session JSONL（或 fallback 的 agent_stdout.log）。含 `step` 的鏈必須讓鏈上 session id 與 session 檔可辨識 id 相交，否則排除；零 `step` 鏈只能用目錄結構配對，分開報。任何路徑部分像複製批（`repairrepl*`、`realrev_repl*`）就不碰。",
        "",
        f"候選 {inv['candidate_attempts_seen']} 個；納入 {inv['eligible_attempts']} 個。排除計數：`{json.dumps(inv['excluded'], ensure_ascii=False, sort_keys=True)}`。",
        "",
        "Colab 的 `vacant do` 批次依交辦方抽查：歸檔的 `vacant-work/` 沒有 `trace/projects/*/chain.ndjson`，只有轉錄與 result.json；本次不拿那些批次硬湊鏈／轉錄對。原因見文末專節。",
        "",
        "## 定義",
        "",
        "- `chain_disk_bytes`：`chain.ndjson` 磁碟位元組＋封印卷磁碟位元組。封印卷若是 gzip，另記未壓縮位元組為 logical；本次資料如無封印卷，兩者相同。",
        "- `chain_plus_objects_disk_bytes`：`chain_disk_bytes`＋同一 trace home 的 `objects/` 全部 blob 磁碟位元組。候選要求一個 trace home 只有一個 project，所以 blob 可歸給同一嘗試。",
        "- 步：主分析用鏈上 `step` 事件數；分組與成長擬合的 x 軸用轉錄中的 assistant tool-call 數。兩者很接近但不必完全相同（差異表在 JSON）。",
        "- 比：`chain_disk_bytes / transcript_bytes`；含 blob 版為 `chain_plus_objects_disk_bytes / transcript_bytes`。",
        "- 百分位用線性內插；線性擬合是單變數最小平方，R² 只作描述。",
        "",
        "## 來源類別分布",
        "",
        "| 類別 | step-chain n | zero-step-chain n |",
        "|---|---:|---:|",
    ]
    labels = sorted(set(primary["sources"]) | set(zero["sources"]))
    for lab in labels:
        lines.append(f"| {lab} | {primary['sources'].get(lab, 0)} | {zero['sources'].get(lab, 0)} |")
    lines += [
        "",
        "## 依來源分開（主分析組＝有 step 的鏈）",
        "",
        "`rfh4_H` 這組含 `rfh4_smoke_H`；另一組把其餘已量到的私有歸檔類別合併。每步、步數分組與線性擬合仍只用 session id 對得上且有 `step` 的鏈；零 `step` 鏈不混入那些分母，只另列「全部有鏈」比例作對照。各組筆數照實列，不拿沒有鏈的批次湊數。",
        "",
        "| 組 | step-chain n | zero-step n | step 鏈/轉錄 | step 鏈+blob/轉錄 | 全部有鏈 鏈/轉錄 | 全部有鏈 鏈+blob/轉錄 | chain bytes/step | chain+blob bytes/step |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sg in result["source_groups"]:
        lines.append(
            f"| {sg['display']} | {sg['n_step_chain']} | {sg['n_zero_step_chain']} | "
            f"{medq(sg['ratio_summaries']['chain_to_transcript'], 4)} | "
            f"{medq(sg['ratio_summaries']['chain_plus_objects_to_transcript'], 4)} | "
            f"{medq(sg['all_chain_ratio_summaries']['chain_to_transcript'], 4)} | "
            f"{medq(sg['all_chain_ratio_summaries']['chain_plus_objects_to_transcript'], 4)} | "
            f"{medq(sg['per_step_summaries']['chain_bytes_per_step'], 1)} | "
            f"{medq(sg['per_step_summaries']['chain_plus_objects_bytes_per_step'], 1)} |"
        )
    lines.append("")
    for sg in result["source_groups"]:
        append_source_group_detail(lines, sg)
    lines += [
        "## 主分析組（有 step 的鏈）整體",
        "",
        f"- n = {primary['n']}；chain step 總數 = {primary['totals']['chain_step_events']}；轉錄 tool-call 總數 = {primary['totals']['transcript_tool_calls']}。",
        f"- 鏈／轉錄（不含 blob）：median [q1,q3] = {medq(primary['ratio_summaries']['chain_to_transcript'], 4)}。",
        f"- 鏈＋blob／轉錄：median [q1,q3] = {medq(primary['ratio_summaries']['chain_plus_objects_to_transcript'], 4)}。",
        f"- 每 step 鏈位元組（不含 blob）：median [q1,q3] = {medq(primary['per_step_summaries']['chain_bytes_per_step'], 1)} bytes/step。",
        f"- 每 step 鏈＋blob 位元組：median [q1,q3] = {medq(primary['per_step_summaries']['chain_plus_objects_bytes_per_step'], 1)} bytes/step。",
        f"- 轉錄每 tool-call 位元組：median [q1,q3] = {medq(primary['per_step_summaries']['transcript_bytes_per_tool_call'], 1)} bytes/call。",
        f"- chain `step` 數與轉錄 tool-call 數完全相同的嘗試：{primary['step_count_agreement']['exact_n']}/{primary['n']}。",
        "",
        "## 依轉錄 tool-call 數分組（主分析組）",
        "",
        "| 步數 | n | 鏈 bytes median [q1,q3] | 鏈+blob bytes median [q1,q3] | 轉錄 bytes median [q1,q3] | 鏈/轉錄 median [q1,q3] |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for g in primary["groups_by_transcript_tool_calls"]:
        lines.append(
            f"| {g['step_bin']} | {g['n']} | {medq(g['chain_disk_bytes'], 0)} | "
            f"{medq(g['chain_plus_objects_disk_bytes'], 0)} | {medq(g['transcript_bytes'], 0)} | "
            f"{medq(g['chain_to_transcript_ratio'], 4)} |"
        )
    lines += [
        "",
        "### 對步數的描述性線性擬合（主分析組）",
        "",
        "| y | slope bytes/call | intercept bytes | R² | n |",
        "|---|---:|---:|---:|---:|",
    ]
    fits = primary["linear_fits_descriptive"]
    for key, label in (("chain_disk_bytes", "chain"), ("chain_plus_objects_disk_bytes", "chain+blob"), ("transcript_bytes", "transcript")):
        f = fits[key]
        lines.append(f"| {label} | {fmt(f['slope'], 1)} | {fmt(f['intercept'], 1)} | {fmt(f['r2'], 4)} | {f['n']} |")
    lines += [
        "",
        "## 零 step 鏈對照",
        "",
        f"- n = {zero['n']}。這批鏈沒有任何 `step` 事件，事件總量主要來自其他類型；它們不能用來估每步病歷成本。",
        f"- 鏈／轉錄（不含 blob）：median [q1,q3] = {medq(zero['ratio_summaries']['chain_to_transcript'], 4)}；鏈＋blob／轉錄：{medq(zero['ratio_summaries']['chain_plus_objects_to_transcript'], 4)}。",
        f"- 事件類型總計：`{json.dumps(zero['event_types_total'], ensure_ascii=False, sort_keys=True)}`。",
        "",
        "## 最長的 5 個嘗試（依轉錄 tool-call 數）",
        "",
        "完整欄位在 `record_size.json` 的 `longest5_by_transcript_tool_calls`；此處列核心數字。",
        "",
        "| rank | 類別 | cohort | transcript calls | chain steps | chain bytes | sealed bytes | objects bytes/count | chain+blob bytes | transcript bytes | 鏈/轉錄 | 鏈+blob/轉錄 | chain bytes/step | chain+blob bytes/step |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, r in enumerate(result["longest5_by_transcript_tool_calls"], 1):
        lines.append(
            f"| {i} | {r['source_label']} | {r['cohort']} | {r['transcript_tool_calls']} | {r['chain_step_events']} | "
            f"{r['chain_disk_bytes']} | {r['sealed_volume_disk_bytes']} | {r['objects_bytes']}/{r['objects_count']} | "
            f"{r['chain_plus_objects_disk_bytes']} | {r['transcript_bytes']} | {fmt(r['chain_to_transcript_ratio'], 4)} | "
            f"{fmt(r['chain_plus_objects_to_transcript_ratio'], 4)} | {fmt(r['chain_bytes_per_step'], 1)} | "
            f"{fmt(r['chain_plus_objects_bytes_per_step'], 1)} |"
        )
    lines += [
        "",
        "### 最長 5 個的完整計數",
        "",
    ]
    for i, r in enumerate(result["longest5_by_transcript_tool_calls"], 1):
        lines += [
            f"#### {i}. {r['source_label']}（{r['cohort']}；{r['sample_id']}）",
            "",
            f"- chain：`chain.ndjson` {r['chain_active_bytes']} bytes；封印卷 {r['sealed_volume_count']} 卷／"
            f"{r['sealed_volume_files']} 檔，磁碟 {r['sealed_volume_disk_bytes']} bytes，未壓縮 "
            f"{r['sealed_volume_uncompressed_bytes']} bytes；chain 磁碟合計 {r['chain_disk_bytes']} bytes，"
            f"logical 合計 {r['chain_logical_bytes']} bytes。",
            f"- chain 事件：{r['chain_events']} 筆（非空行 {r['chain_lines']}、malformed {r['chain_malformed_lines']}）；"
            f"類型分布 `{json.dumps(r['chain_event_types'], ensure_ascii=False, sort_keys=True)}`。",
            f"- objects：{r['objects_count']} 個、{r['objects_bytes']} bytes；三者合計（chain＋sealed＋objects）"
            f"{r['chain_plus_objects_disk_bytes']} bytes（logical {r['chain_plus_objects_logical_bytes']} bytes）。",
            f"- transcript：{r['transcript_kind']}，{r['transcript_files']} 檔、{r['transcript_bytes']} bytes、"
            f"{r['transcript_lines']} 行、malformed {r['transcript_malformed_lines']} 行、tool calls "
            f"{r['transcript_tool_calls']}。",
            f"- 步數與每步：chain steps {r['chain_step_events']}；chain/step {fmt(r['chain_bytes_per_step'], 2)} bytes；"
            f"chain+blob/step {fmt(r['chain_plus_objects_bytes_per_step'], 2)} bytes；transcript/tool-call "
            f"{fmt(r['transcript_bytes_per_tool_call'], 2)} bytes。",
            f"- 比：chain/transcript {fmt(r['chain_to_transcript_ratio'], 6)}；chain+blob/transcript "
            f"{fmt(r['chain_plus_objects_to_transcript_ratio'], 6)}；logical 版分別為 "
            f"{fmt(r['chain_logical_to_transcript_ratio'], 6)}、{fmt(r['chain_plus_objects_logical_to_transcript_ratio'], 6)}。",
            "",
        ]
    lines += [
        "## `vacant do`（重開模式）歸檔批次沒有病歷鏈的原因",
        "",
        "**結論：若問題是『為什麼歸檔裡完全看不到 `trace/projects/*/chain.ndjson`』，答案是 (c)：有寫鏈，但寫在沒被歸檔的 `$VACANT_HOME`。不是 (b)。** 重開模式會把本次執行的 `restart_receipt` append 到專案鏈；歸檔 metadata 裡 e4b_hardpy26 的 P 臂 130/130、confirm3 的 P 臂 170/170、smoke_confirm3 的 P 臂 2/2 都是 `receipt.recorded=true`，且記下的 chain path 形狀是 `$HOME/.vacant/trace/projects/<project_key>/chain.ndjson`（receipt seq 皆為 2）。這是歸檔內 `result.json` 欄位的直接證據；chain 檔本體沒有被帶回，所以無法再直接讀它。",
        "",
        "**但若問題是『為什麼沒有逐步 `step` 病歷』，答案是 (a)：每步掛鉤沒有開。** 無契約的 `vacant do` 走重開模式，`--hooks` 預設關；兩份計畫的 P 臂 argv 都沒有 `--hooks`，config 也只複製 models.json、不載入 Vacant 的 pi 擴充。即使當時把 `$VACANT_HOME` 收進來，能期待的通常也只是 genesis＋`restart_receipt`，不是逐步病歷。",
        "",
        "程式與歸檔對照（批次用的是 rc5-final＝`1d764cc69` 的 0.9.2 wheel）：",
        "",
        "- `vacant_network/adapters/cli.py:47-50`：找不到契約就走 `_do_restart`；所以 `vacant_network/adapters/run.py` 那條有契約路徑（同版本 `:470-489` 的 `_trace_start`）不是這批執行的路徑。",
        "- `vacant_network/adapters/cli.py:119-164、357-358`：重開模式說明每步掛鉤預設不掛，`hooks=bool(args.hooks)`；`vacant_network/adapters/agents.py:447-464` 顯示 pi 的 Vacant extension 只在 hooks 為真時加進 argv。",
        "- `vacant_network/adapters/restart.py:7311-7322`：重開模式的工作目錄放在 `work_root()`；`:6721-6820` 的 `_record_receipt` 用 `Recorder` append `restart_receipt`。",
        "- `vacant_network/trace/recorder.py:116-117、288-293`：trace home 是 `state_dir()/trace`，chain 在 `projects/<project_key>/chain.ndjson`；`vacant_network/intake/statepaths.py:12-22`：`VACANT_HOME` 未設時是 `$HOME/.vacant`，而 `VACANT_WORK` 只改工作目錄，不改 trace home。",
        "- 計畫的 P 臂只設 `VACANT_WORK={logs}/vacant-work`，沒有設 `VACANT_HOME`。harness（`e1bffb91cee3:ops/redo/redo.py:616-686`）把 `{logs}` 指到 cell 內、只歸檔 cell workspace 與本來就在 cell 內的 logs；Colab 收尾（`e1bffb91cee3:ops/redo/colab/vm_run_batch.sh:187-193`）只 `tar -C $RUN_ROOT`。因此漏掉的是 VM 上 run root 外的 `$HOME/.vacant/trace/`。",
        "",
        "證據性質：**混合**。『receipt 曾成功 append、chain path 的形狀』有歸檔 metadata 的直接欄位證據；『實體鏈檔為何不在 tarball』是讀程式＋讀歸檔 metadata 的推定（tar 範圍與環境變數都可直接對照，但 VM 上的鏈檔本體已不可讀）。",
        "",
        "## 誠實邊界",
        "",
        "- 這是磁碟體積對照，不是網路傳輸量、token 數或記憶體成本。",
        "- `objects/` 含輸入、輸出與工作區版本等 blob；把它除以 step 是總存量／步數，不是每步邊際寫入量。",
        "- 零 step 鏈的存在本身只表示這些歸檔的鏈事件類型如此；本分析不推斷原因。",
        "- 線性擬合未調整批次、題型或 agent 差異，也不做檢定。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stdout", action="store_true", help="只印摘要 JSON，不寫檔")
    args = ap.parse_args(argv)
    rows, inventory = collect_rows()
    result = aggregate_rows(rows, inventory)
    if args.stdout:
        print(json.dumps({"inventory": inventory, "step_chain_n": result["step_chain"]["n"],
                          "zero_step_chain_n": result["zero_step_chain"]["n"]}, ensure_ascii=False, indent=2))
        return 0
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_markdown(result), encoding="utf-8")
    print(json.dumps({"wrote": [str(OUT_JSON.name), str(OUT_MD.name)],
                      "eligible": inventory["eligible_attempts"],
                      "step_chain_n": result["step_chain"]["n"],
                      "zero_step_chain_n": result["zero_step_chain"]["n"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
