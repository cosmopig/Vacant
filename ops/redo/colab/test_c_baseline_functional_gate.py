#!/usr/bin/env python3
"""Offline self-test for c_baseline_functional_gate.py (stdlib only)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c_baseline_functional_gate as gate  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def write_json(path: pathlib.Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def cell_dir(root: pathlib.Path, task: str = "ex_task", arm: str = "A") -> pathlib.Path:
    return root / "cells" / task / "r1" / arm


def make_cell(root: pathlib.Path, *, task: str = "ex_task", arm: str = "A",
              infra_void: str | None = None) -> pathlib.Path:
    cdir = cell_dir(root, task, arm)
    write_json(cdir / "cell.json", {
        "cell": f"{task}/r1/{arm}", "task": task, "rep": 1, "arm": arm,
        "infra_void": infra_void,
        "attempts": [{"k": 1, "acc_status": "ok", "acc_run": 2, "acc_passed": 2, "workspace_changed": True}],
    })
    return cdir


def add_acceptance(attempt: pathlib.Path, *, status: str = "ok", run: int = 2) -> None:
    write_json(attempt / "attempt.json", {
        "workspace_changed": True,
        "acc": {"status": status, "run": run, "passed": run, "tests": ["sol_test.py"], "accept": status == "ok"},
    })


def add_files_snapshot(attempt: pathlib.Path, *, changed: bool = True) -> None:
    write_json(attempt / "files.json", {
        "origin": {"sol.py": "0" * 64, "sol_test.py": "1" * 64},
        "final": {"sol.py": ("2" if changed else "0") * 64, "sol_test.py": "1" * 64},
    })


def make_passing_run(root: pathlib.Path) -> None:
    cdir = make_cell(root)
    attempt = cdir / "attempt_1"
    nested = attempt / "logs" / "vacant-work" / "restart-20261129T000000-1" / "attempt_1" / "logs"
    nested.mkdir(parents=True)
    events = [
        {"type": "message_end", "message": {"role": "assistant", "stopReason": "toolUse", "content": [
            {"type": "toolCall", "id": "call_1", "name": "write", "arguments": {"path": "sol.py"}}
        ], "usage": {"input": 10, "output": 5}}},
        {"type": "tool_execution_start", "toolCallId": "call_1", "toolName": "write", "args": {"path": "sol.py"}},
        {"type": "message_end", "message": {"role": "assistant", "stopReason": "stop", "content": [
            {"type": "text", "text": "done"}
        ], "usage": {"input": 20, "output": 5}}},
    ]
    (nested / "agent_stdout.log").write_text("".join(json.dumps(x) + "\n" for x in events), encoding="utf-8")
    add_files_snapshot(attempt, changed=True)
    add_acceptance(attempt, status="ok", run=2)


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = pathlib.Path(td)
        good = tmp / "good"
        make_passing_run(good)
        rep = gate.evaluate_run(good)
        check(rep["pass"] is True, f"passing fake run must pass: {rep['failure_reasons']}")
        check(rep["same_cell_all_three"] == ["ex_task/r1/A"], "the same cell must carry all three evidence classes")
        crit = rep["criteria"]
        check(crit["model_issued_tool_call"]["pass"] and crit["model_issued_tool_call"]["evidence"]["path"].endswith("agent_stdout.log"),
              "tool-call evidence must name the pi JSON log")
        check(crit["workspace_file_written"]["pass"] and crit["workspace_file_written"]["evidence"]["path"].endswith("files.json"),
              "workspace-write evidence must name files.json")
        check(crit["workspace_file_written"]["evidence"]["written_paths"] == ["sol.py"],
              "workspace-write evidence must list the added/modified file")
        check(crit["tests_loaded_module_and_ran"]["pass"] and crit["tests_loaded_module_and_ran"]["evidence"]["run"] == 2,
              "test evidence must show status ok and run count > 0")

        out_p = tmp / "gate-report.json"
        r = subprocess.run([sys.executable, str(HERE / "c_baseline_functional_gate.py"), str(good),
                            "--json", "--out", str(out_p)], capture_output=True, text=True)
        check(r.returncode == 0, f"CLI positive run failed: {r.stderr}\n{r.stdout}")
        cli = json.loads(r.stdout)
        check(cli["pass"] is True and out_p.is_file() and json.loads(out_p.read_text())["pass"] is True,
              "CLI must print and write the machine-readable report")

        empty = tmp / "empty"
        cdir = make_cell(empty)
        attempt = cdir / "attempt_1"
        attempt.mkdir(parents=True)
        (attempt / "agent.log").write_text(json.dumps({
            "type": "message_end",
            "message": {"role": "assistant", "stopReason": "stop", "content": [], "usage": {"input": 10, "output": 50}},
        }) + "\n", encoding="utf-8")
        add_files_snapshot(attempt, changed=False)
        add_acceptance(attempt, status="load_error", run=0)
        rep_bad = gate.evaluate_run(empty)
        check(rep_bad["pass"] is False, "empty-assistant-content fake run must fail")
        check(rep_bad["empty_assistant_content_cells"] == ["ex_task/r1/A"], "empty content cell must be reported")
        r = subprocess.run([sys.executable, str(HERE / "c_baseline_functional_gate.py"), str(empty)],
                           capture_output=True, text=True)
        check(r.returncode == 1 and "empty assistant content cell present" in r.stdout,
              "CLI must exit 1 and explain the empty-content failure")

        infra = tmp / "infra"
        make_cell(infra, infra_void="void×4:no_model_calls")
        rep_infra = gate.evaluate_run(infra)
        check(rep_infra["pass"] is False and rep_infra["all_cells_infra_void"] is True,
              "all-infra_void fake run must fail closed")
    print("c_baseline_functional_gate self-test: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
