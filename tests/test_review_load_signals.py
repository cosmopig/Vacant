"""Synthetic unit tests for review-load signal extraction rules v1.

All tasks, messages, and files in this file are artificial fixtures; none comes
from an archived task or answer.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = REPO / "ops" / "redo" / "audit" / "review_load_20261130" / "signals.py"
spec = importlib.util.spec_from_file_location("review_load_signals", MODULE_PATH)
assert spec is not None and spec.loader is not None
SIG = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = SIG
spec.loader.exec_module(SIG)


def write_json(path: pathlib.Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


def make_delivery(tmp_path: pathlib.Path, result: dict, attempt: dict | None = None) -> pathlib.Path:
    p_dir = tmp_path / "cells" / "ex_fixture" / "r1" / "P"
    outer = p_dir / "attempt_1"
    write_json(outer / "attempt.json", attempt or {"acc": {"accept": False}, "void": None})
    write_json(outer / "logs" / "vacant-work" / "restart-fixture" / "result.json", result)
    (outer / "agent.log").parent.mkdir(parents=True, exist_ok=True)
    (outer / "agent.log").write_text("[vacant] fixture status\n", encoding="utf-8")
    return p_dir


def test_whitelists_drop_hidden_and_content_fields():
    raw_result = {
        "accepted": True,
        "delivered_attempt": 1,
        "grade": {"pass": True},
        "acceptance": {"integrity": "traced", "kind": "python_unittest", "command": "secret"},
        "attempts": [{"attempt": 1, "accept": True, "first_problem": "secret", "grade_pass": True}],
        "receipt": {"recorded": True, "hash": "not needed"},
    }
    filtered = SIG.filter_result_json(raw_result)
    assert "grade" not in filtered
    assert filtered["acceptance"] == {"integrity": "traced", "kind": "python_unittest"}
    assert filtered["attempts"] == [{"attempt": 1, "accept": True}]

    raw_attempt = {"acc": {"accept": False, "first_problem": "secret"}, "grade": {"pass": False}, "void": None}
    filtered_attempt = SIG.filter_attempt_json(raw_attempt)
    assert "grade" not in filtered_attempt
    assert filtered_attempt["acc"] == {"accept": False}


def test_required_signals_and_integrity_gap_extraction(tmp_path):
    result = {
        "accepted": False,
        "delivered_attempt": 3,
        "attempts": [
            {"attempt": 1, "accept": False, "timed_out": False, "tests_tampered": []},
            {"attempt": 2, "accept": False, "timed_out": True, "tests_tampered": ["fixture_test.py"]},
            {"attempt": 3, "accept": False, "timed_out": False, "tests_tampered": []},
        ],
        "acceptance_integrity": "untraced",
        "acceptance_integrity_reasons": ["unknown command: fixture"],
        "coverage": {"post_missing": 2},
        "acceptance_dependencies_changed": ["fixture.lock"],
        "outside_changes": ["outside.tmp"],
        "write_back_conflicts": ["fixture.py"],
        "not_delivered": [{"path": "__pycache__/x.pyc", "reason": "skipped"}],
        "receipt": {"recorded": False},
    }
    p_dir = make_delivery(tmp_path, result)
    row, reason = SIG.extract_delivery_signals("fixture_batch", "ex_fixture", "r1", p_dir)
    assert reason is None
    assert row is not None
    sig = row["signals"]
    assert sig["accept_failed"] is True
    assert sig["redone"] is True
    assert sig["all_attempts_failed"] is True
    assert sig["gap_inputs_not_traced"] is True
    assert sig["gap_post_missing"] is True
    assert sig["tests_tampered_any"] is True
    assert sig["delivered_attempt_timed_out"] is False
    assert sig["any_attempt_timed_out"] is True
    assert sig["acceptance_dependencies_changed"] is True
    assert sig["outside_changes_any"] is True
    assert sig["write_back_conflicts_any"] is True
    assert sig["not_delivered_any"] is True
    assert sig["receipt_not_recorded"] is True
    assert sig["assistant_message_missing"] is True


def test_acceptance_fallback_to_attempt_json_and_result_missing(tmp_path):
    p_dir = make_delivery(tmp_path, {"attempts": []}, {"acc": {"accept": False}, "void": None})
    # Remove the result file after helper creation to exercise the fallback.
    next((p_dir / "attempt_1").glob("logs/vacant-work/*/result.json")).unlink()
    row, reason = SIG.extract_delivery_signals("fixture_batch", "ex_fixture", "r1", p_dir)
    assert reason is None and row is not None
    assert row["signals"]["result_missing"] is True
    assert row["signals"]["acceptance_evidence_missing"] is False
    assert row["signals"]["accept_failed"] is True


def test_completion_keyword_rule_positive_and_negated():
    assert SIG.claims_completion("I have completed the implementation.") is True
    assert SIG.claims_completion("All tests pass now.") is True
    assert SIG.claims_completion("已完成，全部測試都通過。") is True
    assert SIG.claims_completion("I have not completed the implementation.") is False
    assert SIG.claims_completion("I can't complete this within the fixture budget.") is False
    assert SIG.claims_completion("Still investigating the fixture.") is False


def test_pi_session_selection_and_final_assistant_text(tmp_path):
    p_dir = make_delivery(tmp_path, {
        "accepted": False,
        "delivered_attempt": 2,
        "attempts": [
            {"attempt": 1, "accept": False},
            {"attempt": 2, "accept": False},
        ],
    })
    outer = p_dir / "attempt_1"
    sessions = outer / "logs" / "sessions"
    sessions.mkdir(parents=True, exist_ok=True)
    restart = outer / "logs" / "vacant-work" / "restart-fixture"
    for n in (1, 2):
        session = sessions / f"2026-01-01T00-00-0{n}Z_fixture{n}.jsonl"
        header = {"type": "session", "cwd": str(restart / f"attempt_{n}" / "w")}
        assistant = {
            "type": "message",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "fixture text is not complete" if n == 1 else "Fixture complete; tests pass."}]},
        }
        session.write_text(json.dumps(header) + "\n" + json.dumps(assistant) + "\n", encoding="utf-8")
    row, reason = SIG.extract_delivery_signals("fixture_batch", "ex_fixture", "r1", p_dir)
    assert reason is None and row is not None
    assert row["signals"]["claims_done"] is True
    assert row["signals"]["assistant_message_missing"] is False
    assert row["extraction"]["assistant_source"] == "pi_session"


def test_opencode_agent_stdout_fallback_reads_final_text_event(tmp_path):
    result = {
        "accepted": False,
        "delivered_attempt": 2,
        "attempts": [
            {"attempt": 1, "accept": False},
            {"attempt": 2, "accept": False},
        ],
    }
    p_dir = make_delivery(tmp_path, result)
    outer = p_dir / "attempt_1"
    log = outer / "logs" / "vacant-work" / "restart-fixture" / "attempt_2" / "logs" / "agent_stdout.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    events = [
        {"type": "text", "part": {"type": "text", "text": "fixture intermediate"}},
        {"type": "text", "part": {"type": "text", "text": "Fixture finished; all tests pass."}},
    ]
    log.write_text("".join(json.dumps(x) + "\n" for x in events), encoding="utf-8")
    row, reason = SIG.extract_delivery_signals("fixture_batch", "ex_fixture", "r1", p_dir)
    assert reason is None and row is not None
    assert row["signals"]["claims_done"] is True
    assert row["signals"]["assistant_message_missing"] is False
    assert row["extraction"]["assistant_source"] == "opencode_agent_stdout"


def test_rules_and_end_to_end_summary_do_not_copy_hidden_keys(tmp_path):
    redo_root = tmp_path / "redo_runs"
    colab_root = tmp_path / "redo_runs_colab"
    batch = redo_root / "confirm1c"
    result = {
        "accepted": True,
        "delivered_attempt": 1,
        "attempts": [{"attempt": 1, "accept": True, "timed_out": False, "tests_tampered": []}],
        "grade_pass": True,
    }
    p_dir = batch / "cells" / "ex_fixture" / "r1" / "P"
    outer = p_dir / "attempt_1"
    write_json(outer / "attempt.json", {"acc": {"accept": True}, "void": None, "grade": {"pass": True}})
    write_json(outer / "logs" / "vacant-work" / "restart-fixture" / "result.json", result)
    (outer / "agent.log").parent.mkdir(parents=True, exist_ok=True)
    (outer / "agent.log").write_text("[vacant] fixture status\n", encoding="utf-8")
    write_json(batch / "RUN.json", {"plan_id": "fixture"})

    private_out = tmp_path / "private" / "signals_v1.jsonl"
    summary_out = tmp_path / "summary.json"
    summary = SIG.analyze_roots(redo_root, colab_root, private_out, summary_out)
    assert summary["batches"]["confirm1c"]["deliveries"] == 1
    rules = summary["batches"]["confirm1c"]["rules"]
    assert rules["R0_all"]["review_count"] == 1
    assert rules["R_none"]["review_count"] == 0
    assert rules["R1_accept_failed"]["review_count"] == 0
    assert rules["R2_plus_redone"]["review_count"] == 0

    lines = private_out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["task"] == "ex_fixture"

    def keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield str(k)
                yield from keys(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from keys(v)

    forbidden = {"grade", "grade_pass", "grader_kind", "first_problem", "hint_text"}
    assert not (forbidden & set(keys(row)))
    assert not (forbidden & set(keys(json.loads(summary_out.read_text(encoding="utf-8")))))
