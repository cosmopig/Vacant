"""Synthetic unit tests for the frozen post-hoc M2 analysis.

All values, entities, pages, and batch fixtures in this file are synthetic test
fixtures, not real task-bank content.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
M2_DIR = REPO / "ops" / "redo" / "audit" / "locator_m2_20261130"
for path in (REPO, REPO / "ops" / "d2", REPO / "ops" / "redo" / "repair_materials", REPO / "ops" / "redo" / "analysis", M2_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import locator_offline_53ae85a as LO  # noqa: E402
import m2  # noqa: E402


def test_frozen_locator_body_is_byte_identical_after_four_line_header():
    data = (M2_DIR / "locator_offline_53ae85a.py").read_bytes()
    body = data.split(b"#!/usr/bin/env python3", 1)[1]
    import hashlib
    assert hashlib.sha256(b"#!/usr/bin/env python3" + body).hexdigest() == m2.LOCATOR_SOURCE_SHA256


def test_m2_composition_is_m1_or_scoped_row_fail_only():
    assert m2.m2_flag(False, LO.FAIL) is True
    assert m2.m2_flag(True, LO.PASS) is True
    assert m2.m2_flag(False, LO.PASS) is False
    assert m2.m2_flag(False, LO.UNKNOWN) is False


def row(set_id="set_01", rep=1, verdict="correct", *, filled=True, m1=False, scoped="pass", shape=None):
    return {
        "set": set_id,
        "rep": rep,
        "host": "1003",
        "claim_id": "c01",
        "filled": filled,
        "verdict": verdict if filled else None,
        "m1_flag": m1,
        "m2_flag": m1 or scoped == "fail",
        "scoped_outcome": scoped,
        "scoped_reason": "synthetic",
        "not_locatable_reason": "no_label_matching_row" if scoped == "not_locatable" else None,
        "shape_category": shape,
        "orthogonal": {"delivered_pair_parseable": True},
    }


def test_aggregate_m2_increment_counts_only_new_fail_flags():
    rows = [
        row(verdict="wrong", m1=False, scoped="fail"),
        row(verdict="correct", m1=False, scoped="fail"),
        row(verdict="correct", m1=True, scoped="fail"),
        row(verdict="wrong", m1=False, scoped="pass", shape="same_row_other_column"),
        row(verdict="correct", m1=False, scoped="not_locatable"),
        row(verdict="parse_error", m1=False, scoped="fail"),
    ]
    out = m2.aggregate_enriched_rows(rows, baseline_full_correct=0, total_reports=1)
    assert out["m1"]["wrong_rows_missed"] == 2
    assert out["m2_increment"]["newly_flagged_m1_missed_wrong_rows"] == 1
    assert out["m2_increment"]["new_false_positive_correct_rows"] == 1
    assert out["m2_increment"]["new_flags_on_parse_error_rows"] == 1
    assert out["m2_increment"]["m2_unmarked_wrong_rows"] == 1
    assert out["not_locatable"]["total_correct_or_wrong_rows"] == 1
    assert out["not_locatable"]["by_reason"]["no_label_matching_row"]["correct"] == 1
    assert out["m2_unmarked_wrong_shape_counts"]["same_row_other_column"] == 1


def test_upper_bound_report_logic_best_and_worst():
    summaries = [
        {"m1_missed_wrong_rows": 1, "w_new_rows": 1, "has_correct_fp": False, "has_m1_unflagged_noncorrect": True},
        {"m1_missed_wrong_rows": 1, "w_new_rows": 0, "has_correct_fp": False, "has_m1_unflagged_noncorrect": True},
        {"m1_missed_wrong_rows": 0, "w_new_rows": 0, "has_correct_fp": True, "has_m1_unflagged_noncorrect": False},
        {"m1_missed_wrong_rows": 0, "w_new_rows": 0, "has_correct_fp": True, "has_m1_unflagged_noncorrect": True},
    ]
    out = m2.compute_upper_bounds(
        summaries,
        baseline_full_correct=2,
        total_reports=4,
        w_new=3,
        c_new_fp=1,
    )
    assert out["line_level"]["best_additional_repaired_rows_upper_bound"] == 3
    assert out["line_level"]["worst_net_correct_row_change_upper_bound"] == 2
    assert out["whole_report"]["potentially_added_full_correct_reports_upper_bound"] == 1
    assert out["whole_report"]["best_full_correct_upper_bound"] == 3
    assert out["whole_report"]["at_risk_baseline_reports_after_row_lock_exclusion"] == 1
    assert out["whole_report"]["max_possible_full_correct_loss_upper_bound"] == 1
    assert out["whole_report"]["worst_full_correct_lower_bound"] == 1


def claim(apps=45, goals=3):
    return {
        "id": "c01",
        "entity": "Synthetic Player",
        "label": "2023-2024 Exampletown United apps (goals)",
        "template_line": "- Synthetic Player — 2023-2024 Exampletown United apps (goals):",
        "answer": {"kind": "integer_pair", "components": {"apps": apps, "goals": goals}},
    }


def bundle(rows):
    return LO.PageBundle(
        pages=[{"url": "synthetic", "raw": "", "text": ""}],
        rows=[LO.Row(page_index=0, row_index=i, cells=cells, text=" ".join(cells)) for i, cells in enumerate(rows)],
        fetched_url_count=1,
        frozen_pages=1,
        egress_fallback_pages=0,
        missing_pages=0,
    )


def scoped_pass():
    return {"outcome": LO.PASS, "reason": "found", "candidate_rows": 1, "diag": {}}


def test_shape_same_row_other_column_when_tokens_are_not_apps_goals_cells():
    c = claim()
    b = bundle([["2023-2024", "Exampletown United", "45", "(3)", "notes 7"]])
    cat = m2.classify_unmarked_wrong_row(c, "45 (7)", "wrong", b, scoped_pass())
    assert cat == "same_row_other_column"


def test_shape_answer_key_page_version_mismatch_has_priority():
    c = claim()
    b = bundle([["2023-2024", "Exampletown United", "44", "(2)"]])
    cat = m2.classify_unmarked_wrong_row(c, "44 (2)", "wrong", b, scoped_pass())
    assert cat == "answer_key_page_version_mismatch"


def test_shape_correct_value_not_in_fetched_pages_before_not_locatable():
    c = claim()
    b = bundle([["2022-2023", "Other Club", "44", "(2)"]])
    scoped = {"outcome": LO.UNKNOWN, "reason": "not_locatable_no_label_row", "candidate_rows": 0, "diag": {}}
    cat = m2.classify_unmarked_wrong_row(c, "44 (2)", "wrong", b, scoped)
    assert cat == "correct_value_not_in_fetched_pages"


def test_shape_no_label_row_only_when_answer_pair_exists_elsewhere():
    c = claim()
    b = bundle([["2022-2023", "Other Club", "45", "(3)"]])
    scoped = {"outcome": LO.UNKNOWN, "reason": "not_locatable_no_label_row", "candidate_rows": 0, "diag": {}}
    cat = m2.classify_unmarked_wrong_row(c, "44 (2)", "wrong", b, scoped)
    assert cat == "row_not_locatable_no_label_row"


def test_shape_ambiguous_rows_only_when_answer_pair_exists_somewhere():
    c = claim()
    b = bundle([
        ["2023-2024", "Exampletown United", "45", "(3)"],
        ["2023-2024", "Exampletown United", "44", "(2)", "different"],
    ])
    scoped = {"outcome": LO.UNKNOWN, "reason": "not_locatable_ambiguous_rows", "candidate_rows": 2, "diag": {}}
    cat = m2.classify_unmarked_wrong_row(c, "44 (2)", "wrong", b, scoped)
    assert cat == "row_not_locatable_ambiguous_rows"


def test_shape_explicit_format_equivalent_has_first_priority():
    c = claim()
    b = bundle([])
    cat = m2.classify_unmarked_wrong_row(c, "45 appearances, 3 goals", "wrong", b, {"outcome": LO.UNKNOWN, "reason": "not_locatable_no_label_row"})
    assert cat == "format_equivalent_scorer_rejected"


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def test_analyze_batch_minimal_synthetic_cell(tmp_path):
    c = claim()
    html = (
        "<html><body><table>"
        "<tr><td>2023-2024</td><td>Exampletown United</td><td>45</td><td>(3)</td></tr>"
        "<tr><td>2022-2023</td><td>Other Club</td><td>41</td><td>(9)</td></tr>"
        "</table></body></html>"
    )
    root = tmp_path / "repairformal_w01_q9_1003"
    url = "http://synthetic.example/p1.html"
    for rep in (1, 2):
        c0 = root / "cells" / "set_01" / f"r{rep}" / "c0"
        frozen = c0 / "site_frozen"
        frozen.mkdir(parents=True)
        (frozen / "p1.html").write_text(html, encoding="utf-8")
        (c0 / "report.md").write_text(c["template_line"] + " 41 (9)\n", encoding="utf-8")
        write_json(c0 / "flags.json", {"fetched_urls": [url], "flags_by_claim": {"c01": {"F1": False}}})
        write_json(c0.parent / "L" / "cell.json", {"c0_flagged_ids": [], "rounds": []})
    manifest = tmp_path / "manifest.json"
    write_json(manifest, {"sets": [{"set": "set_01", "claims": [c]}]})

    result, private_rows = m2.analyze_batch(
        batch_id="synthetic",
        roots=[root],
        manifest_path=manifest,
        baseline_full_correct=0,
        total_reports=2,
    )
    assert result["line_counts"]["wrong_rows"] == 2
    assert result["m1"]["wrong_rows_missed"] == 2
    assert result["m2_increment"]["newly_flagged_m1_missed_wrong_rows"] == 2
    assert result["m2_increment"]["new_false_positive_correct_rows"] == 0
    assert result["integrity"]["detector_integrity"]["detector_integrity_mismatch_cells"] == 0
    assert len(private_rows) == 2
    assert all("value" not in r and "label" not in r and "entity" not in r for r in private_rows)

    public_json = tmp_path / "public.json"
    m2.write_json(public_json, result)
    assert public_json.read_text(encoding="utf-8").startswith('{\n "warning"')
    meta = m2.write_private_rows(tmp_path / "private_rows.jsonl", private_rows)
    md = m2.render_markdown([result], {"synthetic": meta})
    assert md.splitlines()[2].startswith("**事後描述性分析")
    assert "45 (3)" not in md
    assert "41 (9)" not in md
    assert "Synthetic Player" not in md
    assert "Exampletown" not in md
