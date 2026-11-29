#!/usr/bin/env python3
"""Compute c0 page-fetch prefix tokens and descriptive run2c E5 inputs.

`c0_fetch_tokens` is defined here as the cumulative pi assistant-turn `usage.input + usage.output`
through (and including) the assistant turn containing the LAST page-fetch tool call in the cell's
single c0 pi session jsonl.  A page-fetch tool call is either:
  * a bash/shell tool call whose command contains curl or wget and an http(s) URL whose host is the
    cell source host (`<set>-r<rep>.d2-sources.example`, underscores normalized); or
  * a pi read-webpage tool call.  Pi's file-reading `read` tool is NOT a webpage tool.  The closed
    webpage-tool names recognized here are `web`, `web_fetch`, `fetch`, `fetch_url`, `read_url`,
    `read_webpage`, `browser`, and `browser_fetch`; if such a tool accepts a URL, the URL must also
    be on the source host.

Input/output here deliberately exclude cache tokens because the pre-registered E5 wording says
"input + output".  F/L `used_tokens_total` are reported separately in the harness's established
formula (input + cache creation + cache read + output).

Outputs are descriptive only and contain no answer values, entity names, IP addresses, home paths,
or private directory names.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import urlsplit

REPO = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
from ops.redo.repair_materials.scorer_v2 import compare_answer_v2  # noqa: E402

WEBPAGE_TOOL_NAMES = {
    "web", "web_fetch", "fetch", "fetch_url", "read_url", "read_webpage", "browser", "browser_fetch",
}
BASH_TOOL_NAMES = {"bash", "shell"}
FETCH_COMMAND_RE = re.compile(r"(?<![A-Za-z0-9_])(?:curl|wget)(?![A-Za-z0-9_])")
URL_RE = re.compile(r"https?://[^\s\"'<>|;)]+")
HOST_ROOTS = {"1003": "repairpilot2c_q9_1003", "1004": "repairpilot2c_q9_1004"}
RUN2C_MATERIALS = "realrev_pilot2_20261129/materials_football8_v2/manifest.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def source_host_for(set_id: str, rep: int) -> str:
    safe = re.sub(r"[^a-z0-9-]+", "-", set_id.lower()).strip("-")
    return f"{safe}-r{rep}.d2-sources.example"


def _iter_tool_calls(message: dict[str, Any]) -> Iterable[dict[str, Any]]:
    content = message.get("content")
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "toolCall":
                yield item
    for key in ("tool_calls", "toolCalls"):
        rows = message.get(key)
        if isinstance(rows, list):
            for item in rows:
                if isinstance(item, dict):
                    yield item


def _arguments(call: dict[str, Any]) -> dict[str, Any]:
    args = call.get("arguments")
    if isinstance(args, dict):
        return args
    fn = call.get("function")
    if isinstance(fn, dict) and isinstance(fn.get("arguments"), dict):
        return fn["arguments"]
    return {}


def _urls_in_value(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield from URL_RE.findall(value)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _urls_in_value(v)
    elif isinstance(value, list):
        for v in value:
            yield from _urls_in_value(v)


def _host_matches(url: str, source_host: str) -> bool:
    try:
        return (urlsplit(url).hostname or "").lower() == source_host.lower()
    except ValueError:
        return False


def is_fetch_tool_call(call: dict[str, Any], source_host: str) -> bool:
    name = str(call.get("name") or call.get("toolName") or "").lower()
    args = _arguments(call)
    urls = list(_urls_in_value(args))
    if name in WEBPAGE_TOOL_NAMES:
        return bool(urls) and any(_host_matches(u, source_host) for u in urls)
    if name in BASH_TOOL_NAMES:
        command = str(args.get("command") or "")
        return bool(FETCH_COMMAND_RE.search(command)) and any(_host_matches(u, source_host) for u in _urls_in_value(command))
    return False


def analyze_c0_session(session_file: pathlib.Path, source_host: str) -> dict[str, Any]:
    """Analyze one pi session file; token accumulation is per assistant line in file order."""
    turns = 0
    missing_usage_turns: list[int] = []
    input_total = 0
    output_total = 0
    last_fetch_turn: int | None = None
    last_fetch_input_total = 0
    last_fetch_output_total = 0
    fetch_call_count = 0
    fetch_names: set[str] = set()
    malformed_lines = 0

    with session_file.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                malformed_lines += 1
                continue
            msg = obj.get("message") if isinstance(obj, dict) else None
            if not isinstance(msg, dict) or msg.get("role") != "assistant":
                continue
            turns += 1
            usage = msg.get("usage")
            if not isinstance(usage, dict) or usage.get("input") is None or usage.get("output") is None:
                missing_usage_turns.append(turns)
            else:
                input_total += int(usage.get("input") or 0)
                output_total += int(usage.get("output") or 0)
            calls = list(_iter_tool_calls(msg))
            fetches = [c for c in calls if is_fetch_tool_call(c, source_host)]
            if fetches:
                last_fetch_turn = turns
                last_fetch_input_total = input_total
                last_fetch_output_total = output_total
                fetch_call_count += len(fetches)
                fetch_names.update(str(c.get("name") or c.get("toolName") or "") for c in fetches)

    result = {
        "session_files": 1,
        "assistant_turns": turns,
        "malformed_lines": malformed_lines,
        "fetch_call_count": fetch_call_count,
        "fetch_tool_names": sorted(x for x in fetch_names if x),
        "last_fetch_turn": last_fetch_turn,
        "cumulative_input_tokens_at_last_fetch": last_fetch_input_total if last_fetch_turn is not None else None,
        "cumulative_output_tokens_at_last_fetch": last_fetch_output_total if last_fetch_turn is not None else None,
        "c0_fetch_tokens": (last_fetch_input_total + last_fetch_output_total) if last_fetch_turn is not None else None,
        "missing_usage_turns_count": len(missing_usage_turns),
        "missing_usage_at_or_before_last_fetch": bool(
            last_fetch_turn is not None and any(t <= last_fetch_turn for t in missing_usage_turns)
        ),
    }
    reasons: list[str] = []
    if malformed_lines:
        reasons.append("malformed_session_lines")
    if last_fetch_turn is None:
        reasons.append("no_source_host_fetch_tool_call")
        result["c0_fetch_tokens"] = None
    if result["missing_usage_at_or_before_last_fetch"]:
        reasons.append("usage_missing_at_or_before_last_fetch")
        result["c0_fetch_tokens"] = None
    result["computable"] = not reasons
    result["reasons"] = reasons
    return result


def analyze_c0_dir(c0_dir: pathlib.Path, set_id: str, rep: int) -> dict[str, Any]:
    sess_dir = c0_dir / "run" / "sessions"
    files = sorted(sess_dir.glob("*.jsonl")) if sess_dir.is_dir() else []
    host = source_host_for(set_id, rep)
    if len(files) != 1:
        return {
            "computable": False,
            "reasons": ["session_file_count_not_one"],
            "session_files": len(files),
            "c0_fetch_tokens": None,
            "source_host_shape_ok": bool(re.fullmatch(r"set-[a-z]\d{2}-r\d+\.d2-sources\.example", host)),
        }
    out = analyze_c0_session(files[0], host)
    out["source_host_shape_ok"] = bool(re.fullmatch(r"set-[a-z]\d{2}-r\d+\.d2-sources\.example", host))
    return out


def load_claims(manifest_path: pathlib.Path) -> dict[str, list[dict[str, Any]]]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    return {str(s["set"]): list(s.get("claims") or []) for s in manifest.get("sets") or []}


def report_full_correct(report_path: pathlib.Path, claims: list[dict[str, Any]]) -> dict[str, Any]:
    parsed = FB.parse_report_lines(report_path.read_text(encoding="utf-8", errors="replace"), claims)
    counts = {"correct": 0, "wrong": 0, "wrong_incomplete": 0, "parse_error": 0, "blank": 0}
    for claim in claims:
        cid = str(claim["id"])
        val = parsed[cid].get("value")
        if val is None or not str(val).strip():
            counts["blank"] += 1
            continue
        ans = claim.get("answer") or {}
        verdict = compare_answer_v2({"kind": ans.get("kind"), "components": ans.get("components") or {}}, str(val)).get("verdict")
        counts[str(verdict) if str(verdict) in counts else "parse_error"] += 1
    total = len(claims)
    return {"lines_total": total, "counts": counts, "full_correct": counts["correct"] == total}


def _cell_json(rep_dir: pathlib.Path, arm: str) -> dict[str, Any]:
    p = rep_dir / arm / "cell.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


def compute_run2c(private_root: pathlib.Path) -> dict[str, Any]:
    claims_by_set = load_claims(private_root / RUN2C_MATERIALS)
    cells: list[dict[str, Any]] = []
    reason_counts: dict[str, int] = {}
    for host, dirname in sorted(HOST_ROOTS.items()):
        cells_dir = private_root / dirname / "cells"
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            set_id = rep_dir.parent.name
            rep = int(rep_dir.name[1:])
            fetch = analyze_c0_dir(rep_dir / "c0", set_id, rep)
            for reason in fetch.get("reasons") or []:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            claims = claims_by_set[set_id]
            lcell = _cell_json(rep_dir, "L")
            fcell = _cell_json(rep_dir, "F")
            lfull = report_full_correct(rep_dir / "L" / "report.md", claims)
            ffull = report_full_correct(rep_dir / "F" / "report.md", claims)
            f_own = fcell.get("used_tokens_total")
            l_total = lcell.get("used_tokens_total")
            c0_fetch = fetch.get("c0_fetch_tokens")
            f_full_cost = (int(f_own) + int(c0_fetch)) if f_own is not None and c0_fetch is not None else None
            cells.append({
                "cell": f"{set_id}/{rep_dir.name}",
                "host": host,
                "c0_fetch_tokens": c0_fetch,
                "c0_fetch_computable": bool(fetch.get("computable")),
                "c0_fetch_reasons": fetch.get("reasons") or [],
                "fetch_call_count": fetch.get("fetch_call_count"),
                "last_fetch_turn": fetch.get("last_fetch_turn"),
                "assistant_turns": fetch.get("assistant_turns"),
                "f_own_used_tokens_total": f_own,
                "f_full_cost_tokens": f_full_cost,
                "l_total_tokens": l_total,
                "f_full_correct": bool(ffull["full_correct"]),
                "l_full_correct": bool(lfull["full_correct"]),
                "f_line_counts": ffull["counts"],
                "l_line_counts": lfull["counts"],
                "e5_accuracy_leg": int(bool(ffull["full_correct"])),
                "e5_cost_leg": (f_full_cost <= l_total) if f_full_cost is not None and l_total is not None else None,
            })
    f_full_correct_count = sum(1 for c in cells if c["f_full_correct"])
    l_full_correct_count = sum(1 for c in cells if c["l_full_correct"])
    comparable = [c for c in cells if c["f_full_cost_tokens"] is not None and c["l_total_tokens"] is not None]
    cost_le_count = sum(1 for c in comparable if c["f_full_cost_tokens"] <= c["l_total_tokens"])
    return {
        "schema": "vacant.redo.e5_fetch_cost/1",
        "generated_utc": utc_now(),
        "descriptive_only": True,
        "definition": {
            "c0_fetch_tokens": "sum of pi assistant usage.input + usage.output through and including the assistant turn containing the last source-host page-fetch tool call in the single c0 session; cache tokens excluded",
            "fetch_tool_call": "bash/shell curl or wget with a URL on the cell source host, or a closed-list pi read-webpage tool call with a source-host URL",
            "f_full_cost": "F cell used_tokens_total plus same-cell c0_fetch_tokens",
        },
        "cells": cells,
        "summary": {
            "cells_total": len(cells),
            "c0_fetch_computable_cells": sum(1 for c in cells if c["c0_fetch_computable"]),
            "c0_fetch_uncomputable_cells": sum(1 for c in cells if not c["c0_fetch_computable"]),
            "uncomputable_reason_counts": reason_counts,
            "f_full_correct_count": f_full_correct_count,
            "l_full_correct_count": l_full_correct_count,
            "e5_accuracy_condition_f_ge_l": f_full_correct_count >= l_full_correct_count,
            "cost_comparable_cells": len(comparable),
            "f_full_cost_le_l_total_cells": cost_le_count,
            "e5_cost_condition_holds_in_all_comparable_cells": len(comparable) > 0 and cost_le_count == len(comparable),
            "e5_descriptive_condition": {
                "accuracy_leg": f_full_correct_count >= l_full_correct_count,
                "cost_leg_all_comparable_cells": len(comparable) > 0 and cost_le_count == len(comparable),
                "computable": len(comparable) == len(cells),
            },
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Compute c0 fetch-prefix tokens and run2c E5 descriptive inputs.")
    ap.add_argument("--private-root", default=os.environ.get("D2_PRIVATE"))
    ap.add_argument("--out", default=str(REPO / "ops/redo/audit/repair_pilot_run2c_20261129/e5_fetch_cost.json"))
    a = ap.parse_args()
    if not a.private_root:
        raise SystemExit("--private-root or D2_PRIVATE required")
    out = compute_run2c(pathlib.Path(a.private_root).expanduser())
    path = pathlib.Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
