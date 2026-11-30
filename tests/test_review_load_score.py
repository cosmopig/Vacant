"""Synthetic unit tests for review-load scoring rules v1.

All tasks, outcomes, and files in this file are artificial fixtures; none comes
from an archived task or answer.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = REPO / "ops" / "redo" / "audit" / "review_load_20261130" / "score.py"
spec = importlib.util.spec_from_file_location("review_load_score", MODULE_PATH)
assert spec is not None and spec.loader is not None
SCORE = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = SCORE
spec.loader.exec_module(SCORE)


def write_json(path: pathlib.Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def signal_row(batch: str, task: str, rep: str, **signals):
    base = {name: False for name in SCORE.SIG.SIGNAL_ORDER}
    base.update(signals)
    return {
        "schema": SCORE.SIG.SCHEMA,
        "analysis_status": SCORE.SIG.ANALYSIS_STATUS,
        "rules_version": "v1",
        "batch": batch,
        "task": task,
        "rep": rep,
        "arm": "P",
        "outer_attempt": "attempt_1",
        "signals": base,
        "extraction": {},
    }


def write_cell(root: pathlib.Path, batch: str, task: str, rep: str, *, passed: bool, accepted: bool, infra_void=None) -> None:
    rep_no = int(rep[1:])
    write_json(
        root / batch / "cells" / task / rep / "P" / "cell.json",
        {
            "cell": f"{task}/{rep}/P",
            "task": task,
            "rep": rep_no,
            "arm": "P",
            "accepted": accepted,
            "pass": passed,
            "infra_void": infra_void,
        },
    )


def make_fixture(tmp_path: pathlib.Path):
    batch = "fixture_batch"
    rows = [
        signal_row(batch, "ex_task_alpha", "r1"),
        signal_row(batch, "ex_task_beta", "r1", accept_failed=True, claims_done=True),
        signal_row(batch, "ex_task_gamma", "r1", redone=True),
        signal_row(batch, "ex_task_delta", "r1"),
        signal_row(batch, "ex_task_epsilon", "r1", accept_failed=True),
        signal_row(batch, "ex_task_zeta", "r1", accept_failed=True),
    ]
    redo = tmp_path / "redo_runs"
    write_cell(redo, batch, "ex_task_alpha", "r1", passed=True, accepted=True)
    write_cell(redo, batch, "ex_task_beta", "r1", passed=False, accepted=True)
    write_cell(redo, batch, "ex_task_gamma", "r1", passed=False, accepted=False)
    write_cell(redo, batch, "ex_task_delta", "r1", passed=False, accepted=False)
    write_cell(redo, batch, "ex_task_epsilon", "r1", passed=True, accepted=True)
    write_cell(redo, batch, "ex_task_zeta", "r1", passed=False, accepted=False, infra_void="fixture_infra")
    signals_path = tmp_path / "private" / "signals_v1.jsonl"
    signals_path.parent.mkdir(parents=True, exist_ok=True)
    signals_path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    return batch, rows, redo, tmp_path / "redo_runs_colab", signals_path


def run_fixture_score(tmp_path: pathlib.Path):
    batch, _rows, redo, colab, signals_path = make_fixture(tmp_path)
    digest = hashlib.sha256(signals_path.read_bytes()).hexdigest()
    private_out = tmp_path / "private" / "score_v1_rows.jsonl"
    summary_out = tmp_path / "out" / "score_v1_summary.json"
    markdown_out = tmp_path / "out" / "REVIEW_LOAD.md"
    summary = SCORE.score_inputs(
        signals_path,
        redo,
        colab,
        private_out,
        summary_out,
        markdown_out,
        expected_signals_sha256=digest,
    )
    return batch, summary, private_out, summary_out, markdown_out


def test_rule_ratios_error_coverage_and_miss_split(tmp_path):
    _batch, summary, _private_out, _summary_out, _markdown_out = run_fixture_score(tmp_path)
    overall = summary["overall"]
    assert overall["deliveries"] == 5
    assert overall["errors"] == 3
    assert overall["error_delivered_wrong_count"] == 1
    assert overall["error_not_delivered_count"] == 2
    assert summary["denominator"]["infra_void_excluded"] == 1

    r_none = overall["rules"]["R_none"]
    assert r_none["review_count"] == 0
    assert r_none["review_ratio"] == 0.0
    assert r_none["error_coverage_count"] == 0
    assert r_none["error_coverage_ratio"] == 0.0
    assert r_none["missed_error_count"] == 3
    assert r_none["missed_error_delivered_wrong_count"] == 1
    assert r_none["missed_error_not_delivered_count"] == 2
    assert r_none["flagged_error_ratio"] is None
    assert r_none["unflagged_error_ratio"] == pytest.approx(3 / 5)

    r1 = overall["rules"]["R1_accept_failed"]
    assert r1["review_count"] == 2
    assert r1["review_ratio"] == pytest.approx(2 / 5)
    assert r1["error_coverage_count"] == 1
    assert r1["error_coverage_ratio"] == pytest.approx(1 / 3)
    assert r1["missed_error_count"] == 2
    assert r1["missed_error_delivered_wrong_count"] == 0
    assert r1["missed_error_not_delivered_count"] == 2
    assert r1["flagged_error_ratio"] == pytest.approx(1 / 2)
    assert r1["unflagged_error_ratio"] == pytest.approx(2 / 3)

    r2 = overall["rules"]["R2_plus_redone"]
    assert r2["review_count"] == 3
    assert r2["error_coverage_count"] == 2
    assert r2["error_coverage_ratio"] == pytest.approx(2 / 3)
    assert r2["missed_error_count"] == 1
    assert r2["missed_error_delivered_wrong_count"] == 0
    assert r2["missed_error_not_delivered_count"] == 1
    assert r2["flagged_error_ratio"] == pytest.approx(2 / 3)
    assert r2["unflagged_error_ratio"] == pytest.approx(1 / 2)

    r5 = overall["rules"]["R5_claimed_done_but_failed"]
    assert r5["review_count"] == 1
    assert r5["error_coverage_count"] == 1
    assert r5["error_coverage_ratio"] == pytest.approx(1 / 3)
    assert r5["missed_error_count"] == 2
    assert r5["flagged_error_ratio"] == 1.0
    assert r5["unflagged_error_ratio"] == pytest.approx(2 / 4)

    r0 = overall["rules"]["R0_all"]
    assert r0["error_coverage_count"] == 3
    assert r0["error_coverage_ratio"] == 1.0
    assert r0["missed_error_count"] == 0
    assert r0["flagged_error_ratio"] == pytest.approx(3 / 5)
    assert r0["unflagged_error_ratio"] is None


def test_repo_outputs_are_aggregate_only_and_private_rows_have_hash(tmp_path):
    _batch, summary, private_out, summary_out, markdown_out = run_fixture_score(tmp_path)
    summary_text = summary_out.read_text(encoding="utf-8")
    markdown = markdown_out.read_text(encoding="utf-8")
    forbidden = ["ex_task_alpha", "ex_task_beta", "ex_task_gamma", "ex_task_delta", "ex_task_epsilon", "ex_task_zeta"]
    assert not any(x in summary_text for x in forbidden)
    assert not any(x in markdown for x in forbidden)
    assert "事後描述性分析，非預註冊比較；不做檢定；不下「可取代人工」的結論" in markdown
    assert "R3 與 R2 相同" in markdown

    private_lines = private_out.read_text(encoding="utf-8").splitlines()
    assert len(private_lines) == 6
    first = json.loads(private_lines[0])
    assert first["task"] == "ex_task_alpha"
    assert "grader_kind" not in first["hidden"]
    digest = hashlib.sha256(private_out.read_bytes()).hexdigest()
    assert summary["private_score_rows_sha256"] == digest
    assert str(digest) in markdown


def test_signals_hash_mismatch_fails_closed(tmp_path):
    _batch, _rows, redo, colab, signals_path = make_fixture(tmp_path)
    with pytest.raises(ValueError, match="sha256 mismatch"):
        SCORE.score_inputs(
            signals_path,
            redo,
            colab,
            tmp_path / "private" / "score.jsonl",
            tmp_path / "out" / "summary.json",
            tmp_path / "out" / "REVIEW_LOAD.md",
            expected_signals_sha256="0" * 64,
        )


def test_first_stage_crosscheck_accepts_matching_review_counts(tmp_path):
    batch, _rows, redo, colab, signals_path = make_fixture(tmp_path)
    digest = hashlib.sha256(signals_path.read_bytes()).hexdigest()
    private_out = tmp_path / "private" / "score_v1_rows.jsonl"
    summary_out = tmp_path / "out" / "score_v1_summary.json"
    markdown_out = tmp_path / "out" / "REVIEW_LOAD.md"

    rows = SCORE.score_rows(SCORE.load_signal_rows(signals_path, digest), redo, colab)
    scored = [row for row in rows if not row["hidden"]["infra_void"]]
    first_rules = {
        rule: {
            "review_count": sum(1 for row in scored if row["rules"][rule]),
            "review_ratio": sum(1 for row in scored if row["rules"][rule]) / len(scored),
        }
        for rule in SCORE.RULE_NAMES
    }
    first = {
        "batches": {batch: {"deliveries": len(scored), "rules": first_rules}},
        "overall": {"deliveries": len(scored), "rules": first_rules},
    }
    first_path = tmp_path / "signals_v1_summary.json"
    write_json(first_path, first)
    summary = SCORE.score_inputs(
        signals_path,
        redo,
        colab,
        private_out,
        summary_out,
        markdown_out,
        expected_signals_sha256=digest,
        first_stage_summary=first_path,
    )
    assert summary["first_stage_crosscheck"] == {"checked": True, "mismatches": 0}
