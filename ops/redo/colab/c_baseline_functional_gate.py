#!/usr/bin/env python3
"""Functional smoke gate for the direction-C baseline (stdlib only).

Reads a redo run root and decides whether at least one finished cell proves all three
minimum functional facts from records:
  1. the model issued a tool call;
  2. a workspace file was written (added or modified in the harness file snapshot);
  3. the acceptance tests loaded and actually ran at least one test.

The same cell must carry all three pieces of evidence. The gate also fails closed when
any cell's non-error assistant ``message_end`` records are all empty-content messages
(the 2026-11-29 Qwen FP8 failure shape), or when every cell is infra_void. It is a
smoke/operational gate only; it says nothing about task quality or pass rate.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any, Iterable

LOG_NAMES = {"agent.log", "agent_stdout.log"}
ASSISTANT_EVENT_TYPES = {"message_end", "turn_end"}
TOOL_CONTENT_TYPES = {"toolcall", "tool_call", "tooluse", "tool_use"}


def _read_json(path: pathlib.Path) -> dict[str, Any] | None:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def _iter_json_lines(path: pathlib.Path) -> Iterable[tuple[int, dict[str, Any]]]:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            for line_no, line in enumerate(f, 1):
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    yield line_no, obj
    except OSError:
        return


def _content_has_tool_call(content: Any) -> bool:
    if not isinstance(content, list):
        return False
    for item in content:
        if isinstance(item, dict) and str(item.get("type", "")).lower() in TOOL_CONTENT_TYPES:
            return True
    return False


def _content_substantive(content: Any) -> bool:
    """Whether assistant content is more than an empty content container.

    pi represents a parsed tool call as a content item of type ``toolCall``; that is
    substantive for this failure-shape check even when there is no prose text.
    """
    if content is None:
        return False
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        for item in content:
            if isinstance(item, str) and item.strip():
                return True
            if isinstance(item, dict):
                typ = str(item.get("type", "")).lower()
                if typ in TOOL_CONTENT_TYPES:
                    return True
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    return True
                # Unknown non-empty content parts are substantive rather than silently
                # treating an unfamiliar successful shape as the empty-output failure.
                for key, value in item.items():
                    if key == "type":
                        continue
                    if isinstance(value, str) and value.strip():
                        return True
                    if not isinstance(value, str) and value not in (None, False, [], {}):
                        return True
            elif item not in (None, False, "", [], {}):
                return True
        return False
    if isinstance(content, dict):
        return bool(content)
    return bool(content)


def scan_agent_log(path: pathlib.Path) -> dict[str, Any]:
    """Scan one pi JSON stdout log for tool-call and assistant-content evidence."""
    tool_evidence = None
    assistant_total = 0
    assistant_non_error = 0
    assistant_substantive = 0
    assistant_empty_non_error = 0
    for line_no, ev in _iter_json_lines(path):
        typ = ev.get("type")
        if typ == "tool_execution_start" and tool_evidence is None:
            tool_evidence = {
                "path": str(path),
                "line": line_no,
                "kind": "tool_execution_start",
                "tool": ev.get("toolName"),
                "tool_call_id": ev.get("toolCallId"),
            }
        if typ not in ASSISTANT_EVENT_TYPES:
            continue
        msg = ev.get("message")
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        content = msg.get("content")
        if tool_evidence is None and _content_has_tool_call(content):
            tool_evidence = {
                "path": str(path),
                "line": line_no,
                "kind": "assistant_content_toolCall",
                "tool": next(
                    (item.get("name") for item in content if isinstance(item, dict)
                     and str(item.get("type", "")).lower() in TOOL_CONTENT_TYPES),
                    None,
                ),
                "tool_call_id": next(
                    (item.get("id") for item in content if isinstance(item, dict)
                     and str(item.get("type", "")).lower() in TOOL_CONTENT_TYPES),
                    None,
                ),
            }
        # turn_end duplicates the message_end assistant object. Counting both does not
        # affect the boolean failure shape, but message_end alone is enough whenever it
        # exists. To keep the counts interpretable, only message_end enters them.
        if typ != "message_end":
            continue
        assistant_total += 1
        if msg.get("stopReason") == "error":
            continue
        assistant_non_error += 1
        if _content_substantive(content):
            assistant_substantive += 1
        else:
            assistant_empty_non_error += 1
    return {
        "tool_evidence": tool_evidence,
        "assistant_message_end_total": assistant_total,
        "assistant_message_end_non_error": assistant_non_error,
        "assistant_message_end_substantive": assistant_substantive,
        "assistant_message_end_empty_non_error": assistant_empty_non_error,
    }


def _workspace_write_evidence(attempt_dir: pathlib.Path, attempt_json: dict[str, Any] | None) -> dict[str, Any] | None:
    files_obj = _read_json(attempt_dir / "files.json")
    if files_obj and isinstance(files_obj.get("origin"), dict) and isinstance(files_obj.get("final"), dict):
        origin = files_obj["origin"]
        final = files_obj["final"]
        added_or_modified = sorted(
            rel for rel, digest in final.items()
            if origin.get(rel) != digest
        )
        if added_or_modified:
            return {
                "path": str(attempt_dir / "files.json"),
                "field": "origin/final snapshot digests",
                "written_paths": added_or_modified[:50],
                "written_path_count": len(added_or_modified),
            }
    if attempt_json and attempt_json.get("workspace_changed") is True:
        return {
            "path": str(attempt_dir / "attempt.json"),
            "field": "workspace_changed",
            "value": True,
        }
    return None


def _tests_ran_evidence(attempt_dir: pathlib.Path, attempt_json: dict[str, Any] | None,
                        cell_json: dict[str, Any], attempt_no: int | None) -> dict[str, Any] | None:
    if attempt_json:
        acc = attempt_json.get("acc")
        if isinstance(acc, dict):
            run = acc.get("run")
            tests = acc.get("tests")
            if acc.get("status") == "ok" and isinstance(run, int) and run > 0 and isinstance(tests, list) and tests:
                return {
                    "path": str(attempt_dir / "attempt.json"),
                    "field": "acc.status/acc.run/acc.tests",
                    "status": acc.get("status"),
                    "run": run,
                    "passed": acc.get("passed"),
                    "tests": tests[:20],
                }
    for summary in cell_json.get("attempts") or []:
        if not isinstance(summary, dict):
            continue
        if attempt_no is not None and summary.get("k") != attempt_no:
            continue
        run = summary.get("acc_run")
        if summary.get("acc_status") == "ok" and isinstance(run, int) and run > 0:
            return {
                "path": str(attempt_dir.parent / "cell.json"),
                "field": "attempts[].acc_status/acc_run",
                "status": summary.get("acc_status"),
                "run": run,
                "passed": summary.get("acc_passed"),
            }
    return None


def _attempt_number(path: pathlib.Path) -> int | None:
    try:
        return int(path.name.rsplit("_", 1)[1])
    except (IndexError, ValueError):
        return None


def evaluate_cell(cell_dir: pathlib.Path) -> dict[str, Any]:
    cell_json = _read_json(cell_dir / "cell.json") or {}
    attempts: list[dict[str, Any]] = []
    aggregate = {
        "assistant_message_end_total": 0,
        "assistant_message_end_non_error": 0,
        "assistant_message_end_substantive": 0,
        "assistant_message_end_empty_non_error": 0,
    }
    first_tool = None
    first_write = None
    first_tests = None
    scanned_logs: list[str] = []

    for attempt_dir in sorted(p for p in cell_dir.glob("attempt_*") if p.is_dir()):
        attempt_json = _read_json(attempt_dir / "attempt.json")
        attempt_no = _attempt_number(attempt_dir)
        log_reports = []
        attempt_tool = None
        for log_path in sorted(p for p in attempt_dir.rglob("*") if p.is_file() and p.name in LOG_NAMES):
            rep = scan_agent_log(log_path)
            scanned_logs.append(str(log_path))
            log_reports.append({"path": str(log_path), **{k: v for k, v in rep.items() if k != "tool_evidence"}})
            if attempt_tool is None and rep["tool_evidence"] is not None:
                attempt_tool = rep["tool_evidence"]
            if first_tool is None and rep["tool_evidence"] is not None:
                first_tool = rep["tool_evidence"]
            for key in aggregate:
                aggregate[key] += int(rep[key])
        write_ev = _workspace_write_evidence(attempt_dir, attempt_json)
        test_ev = _tests_ran_evidence(attempt_dir, attempt_json, cell_json, attempt_no)
        if first_write is None and write_ev is not None:
            first_write = write_ev
        if first_tests is None and test_ev is not None:
            first_tests = test_ev
        attempts.append({
            "attempt_dir": str(attempt_dir),
            "tool_call": attempt_tool is not None,
            "workspace_file_written": write_ev is not None,
            "tests_loaded_and_ran": test_ev is not None,
            "logs": log_reports,
        })

    non_error = aggregate["assistant_message_end_non_error"]
    empty_assistant_content = non_error > 0 and aggregate["assistant_message_end_substantive"] == 0
    all_three = first_tool is not None and first_write is not None and first_tests is not None
    return {
        "cell": cell_json.get("cell") or "/".join(cell_dir.parts[-3:]),
        "cell_dir": str(cell_dir),
        "infra_void": cell_json.get("infra_void"),
        "all_three_in_cell": all_three,
        "empty_assistant_content_cell": empty_assistant_content,
        "assistant_counts": aggregate,
        "scanned_log_count": len(scanned_logs),
        "evidence": {
            "model_issued_tool_call": first_tool,
            "workspace_file_written": first_write,
            "tests_loaded_module_and_ran": first_tests,
        },
        "attempts": attempts,
    }


def evaluate_run(run_root: pathlib.Path) -> dict[str, Any]:
    root = pathlib.Path(run_root)
    cells_dir = root / "cells"
    cell_jsons = sorted(cells_dir.glob("*/r*/*/cell.json")) if cells_dir.is_dir() else []
    cells = [evaluate_cell(p.parent) for p in cell_jsons]

    def first_evidence(key: str) -> dict[str, Any] | None:
        for cell in cells:
            ev = cell["evidence"].get(key)
            if ev is not None:
                return {"cell": cell["cell"], **ev}
        return None

    criteria = {
        "model_issued_tool_call": {
            "pass": first_evidence("model_issued_tool_call") is not None,
            "evidence": first_evidence("model_issued_tool_call"),
        },
        "workspace_file_written": {
            "pass": first_evidence("workspace_file_written") is not None,
            "evidence": first_evidence("workspace_file_written"),
        },
        "tests_loaded_module_and_ran": {
            "pass": first_evidence("tests_loaded_module_and_ran") is not None,
            "evidence": first_evidence("tests_loaded_module_and_ran"),
        },
    }
    all_three_cells = [c["cell"] for c in cells if c["all_three_in_cell"]]
    empty_cells = [c["cell"] for c in cells if c["empty_assistant_content_cell"]]
    all_infra_void = bool(cells) and all(bool(c.get("infra_void")) for c in cells)
    reasons = []
    if not cells:
        reasons.append("no completed cell.json records found")
    if not all_three_cells:
        reasons.append("no single cell carries all three required pieces of evidence")
    if empty_cells:
        reasons.append("empty assistant content cell present")
    if all_infra_void:
        reasons.append("every cell is infra_void")
    passed = bool(cells) and bool(all_three_cells) and not empty_cells and not all_infra_void
    return {
        "run_root": str(root),
        "pass": passed,
        "verdict": "PASS" if passed else "FAIL",
        "cells_seen": len(cells),
        "criteria": criteria,
        "same_cell_all_three": all_three_cells,
        "empty_assistant_content_cells": empty_cells,
        "all_cells_infra_void": all_infra_void,
        "failure_reasons": reasons,
        "cells": cells,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_root", type=pathlib.Path)
    ap.add_argument("--out", type=pathlib.Path, help="write the full machine-readable gate report here")
    ap.add_argument("--json", action="store_true", help="print the full machine-readable gate report")
    a = ap.parse_args(argv)
    report = evaluate_run(a.run_root)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"functional_gate={report['verdict']} cells={report['cells_seen']}")
        for name, item in report["criteria"].items():
            ev = item["evidence"] or {}
            print(f"{name}: pass={item['pass']} evidence={ev.get('path') or 'NONE'}")
        if report["empty_assistant_content_cells"]:
            print("empty_assistant_content_cells=" + ",".join(report["empty_assistant_content_cells"]))
        if report["failure_reasons"]:
            print("failure_reasons=" + "; ".join(report["failure_reasons"]))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
