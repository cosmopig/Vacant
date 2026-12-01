#!/usr/bin/env python3
"""Offline self-test for c_baseline_analysis.py (stdlib only)."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c_baseline_analysis as ana  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def write_restart(cell: pathlib.Path, name: str, attempts: list[dict]) -> None:
    d = cell / "attempt_1" / "logs" / "vacant-work" / name
    d.mkdir(parents=True)
    (d / "result.json").write_text(json.dumps({"attempts": attempts}), encoding="utf-8")


def test_mcnemar() -> None:
    check(abs(ana.mcnemar_exact(0, 2) - 0.5) < 1e-12, "McNemar(0,2) must be 0.5")
    check(abs(ana.mcnemar_exact(5, 21) - 0.002493917942047119) < 1e-12,
          "McNemar(5,21) must match the exact two-sided binomial value")
    check(ana.mcnemar_exact(0, 0) == 1.0, "McNemar with no discordant pair is 1")


def test_trigger_rules() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        cell = root / "cell"
        write_restart(cell, "restart-one", [
            {"attempt": 1, "accept": False, "timed_out": True, "time_limit_s": 600.0, "wall_s": 10.0},
            {"attempt": 2, "accept": True, "timed_out": False, "time_limit_s": 600.0, "wall_s": 5.0},
            {"attempt": 3, "accept": True, "time_limit_s": 600.0, "wall_s": 4.0},
        ])
        info = ana.restart_info(cell)
        check(info["status"] == "known" and info["trigger"] is True,
              "first inner accept=false must trigger the route")
        check(info["first_wall_s"] == 10.0 and info["inner_attempts"] == 3,
              "trigger extraction must keep first wall and attempt count")
        check((info["hit600_n"], info["timed_out_denominator"]) == (1, 2),
              "600 s hit denominator counts only attempts with boolean timed_out")

    with tempfile.TemporaryDirectory() as td:
        cell = pathlib.Path(td) / "cell"
        write_restart(cell, "restart-one", [{"attempt": 1, "accept": None, "wall_s": 1.0}])
        check(ana.restart_info(cell)["status"] == "unknown", "accept null must be UNKNOWN")

    with tempfile.TemporaryDirectory() as td:
        cell = pathlib.Path(td) / "cell"
        write_restart(cell, "restart-one", [{"attempt": 1, "accept": True, "wall_s": 1.0}])
        write_restart(cell, "restart-two", [{"attempt": 1, "accept": True, "wall_s": 1.0}])
        check(ana.restart_info(cell)["status"] == "unknown", "multiple restart results must be UNKNOWN")

    with tempfile.TemporaryDirectory() as td:
        cell = pathlib.Path(td) / "cell"
        write_restart(cell, "restart-one", [
            {"attempt": 1, "accept": False, "wall_s": 1.0},
            {"attempt": 3, "accept": True, "wall_s": 1.0},
        ])
        check(ana.restart_info(cell)["status"] == "unknown", "non-contiguous attempt numbers must be UNKNOWN")


def xy_row(task: str, rep: int, xp: bool, yp: bool, xv: bool = True, yv: bool = True) -> dict:
    return {
        "task": task, "rep": rep,
        "x_valid": xv, "x_pass": xp, "x_reason": "completed" if xv else "missing",
        "y_valid": yv, "y_pass": yp, "y_reason": "completed" if yv else "trigger UNKNOWN: test",
    }


def test_task_unit_contrast() -> None:
    rows = [
        xy_row("t1", 1, True, False), xy_row("t1", 2, True, False),
        xy_row("t2", 1, False, True), xy_row("t2", 2, True, True, xv=False),
        xy_row("t3", 1, True, False, yv=False),
    ]
    out = ana.contrast_tasks(rows, "x", "y")
    check(out["n_valid_tasks"] == 2, "tasks with no common valid rep must be excluded")
    check(abs(out["point_diff_pp"] - 0.0) < 1e-12,
          "contrast unit must be task-level mean, not pooled cells")
    check(out["per_task_common_rep_counts"] == {"t1": 2, "t2": 1},
          "per-task common rep counts must reflect inside-task intersection")
    check(out["excluded_tasks"] and out["excluded_tasks"][0]["task"] == "t3",
          "excluded tasks must be listed with reasons")


def wall_row(task: str, rep: int, two: float | None, large: float | None,
             valid: bool = True) -> dict:
    return {
        "task": task, "rep": rep,
        "two_stage_valid": valid, "large_a_valid": valid,
        "two_stage_wall_s": two, "large_a_wall_s": large,
    }


def test_wall_ratio_of_sums() -> None:
    rows = [
        wall_row("t1", 1, 10.0, 5.0), wall_row("t1", 2, 20.0, 10.0),
        wall_row("t2", 1, 10.0, 10.0), wall_row("t2", 2, 100.0, 1.0, valid=False),
        wall_row("t3", 1, 1.0, 1.0, valid=False),
    ]
    out = ana.wall_ratio(rows)
    check(out["n_valid_tasks"] == 2, "wall ratio uses tasks with at least one common valid rep")
    check(abs(out["point_ratio"] - 1.6) < 1e-12,
          "wall ratio must be ratio of sums (40/25), not mean of per-task ratios")
    check(out["per_task_common_rep_counts"] == {"t1": 2, "t2": 1},
          "wall ratio records per-task common rep counts")
    again = ana.wall_ratio(rows)
    check(again["bootstrap95"] == out["bootstrap95"], "wall bootstrap must be deterministic for the frozen seed")


def rec(passv: bool, wall: float = 10.0) -> dict:
    return {
        "present": True, "missing": False, "infra_void": False, "pass": passv,
        "accepted": passv, "accepted_but_wrong": False, "grader_kind": "visible_tests_pristine",
        "agent_wall_s": wall, "context_overflow": False, "n_attempts": 1,
    }


def test_common_reps_ignore_large_only_r3() -> None:
    small = {"tasks": ["t"], "reps": 2, "cells": {}}
    large = {"tasks": ["t"], "reps": 3, "cells": {}}
    for rep in (1, 2):
        small["cells"][("t", rep, "A")] = rec(False)
        small["cells"][("t", rep, "P")] = rec(True)
    large["cells"][("t", 1, "A")] = rec(True, wall=5.0)
    large["cells"][("t", 2, "A")] = rec(True, wall=5.0)
    large["cells"][("t", 3, "A")] = rec(False, wall=5.0)
    triggers = {
        ("t", 1): {"status": "known", "trigger": False, "first_accept": True, "first_wall_s": 2.0, "inner_attempts": 1, "why": None},
        ("t", 2): {"status": "known", "trigger": False, "first_accept": True, "first_wall_s": 2.0, "inner_attempts": 1, "why": None},
    }
    rows, anomalies = ana.routing_rows(small, large, triggers)
    check(not anomalies, "consistent first-accept/final-pass fixture must not create anomalies")
    contrast = ana.contrast_tasks(rows, "large_a", "small_a")
    check(contrast["per_task_common_rep_counts"] == {"t": 2},
          "large-model r3 must not enter when the small model has only r1/r2")
    check(abs(contrast["point_diff_pp"] - 100.0) < 1e-12,
          "common-rep restriction must use only r1/r2 even though large r3 exists")


def main() -> int:
    test_mcnemar()
    test_trigger_rules()
    test_task_unit_contrast()
    test_wall_ratio_of_sums()
    test_common_reps_ignore_large_only_r3()
    print("c_baseline_analysis self-test: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
