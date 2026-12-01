"""Synthetic blind-selection tests for P-LLM; no private data or model calls."""
from __future__ import annotations

import ast
import builtins
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

import pllm_select  # noqa: E402


def claims() -> list[dict]:
    return [
        {"id": "c01", "label": "row one", "template_line": "- row one: ", "structure_type": "table_multi_row"},
        {"id": "c02", "label": "row two", "template_line": "- row two: ", "structure_type": "table_multi_row"},
        {"id": "c03", "label": "row three", "template_line": "- row three: ", "structure_type": "table_multi_row"},
    ]


def report(v1: str = "10 (2)", v2: str = "4 (1)", v3: str = "7 (0)") -> str:
    return f"# synthetic\n\n- row one: {v1}\n- row two: {v2}\n- row three: {v3}\n"


def result(values: dict[str, str], ok: bool = True) -> dict:
    return {"ok": ok, "merged": values}


def test_selection_tie_breaks_to_lowest_candidate_index() -> None:
    reports = {1: report(), 2: report()}
    flagged = {1: ["c03"], 2: []}
    good = result({"row one": "10 (2)", "row two": "4 (1)", "row three": "7 (0)"})
    outputs = {2: {1: good, 2: good}, 1: {1: good, 2: good}}
    got = pllm_select.select_candidate(reports, claims(), flagged, outputs, 0.5)
    assert got["adopted"] is True
    assert got["selected_candidate_index"] == 1
    assert got["denominator"] == 5
    assert got["best_rate"] == 1.0


def test_selection_rejects_below_tau_and_counts_whitespace_normalized_match() -> None:
    reports = {1: report(v1="10   (2)"), 2: report(v1="bad", v2="bad")}
    flagged = {1: [], 2: []}
    cand = result({"row one": "10 (2)", "row two": "4 (1)", "row three": "找不到"})
    outputs = {1: {1: cand, 2: cand}}
    got = pllm_select.select_candidate(reports, claims(), flagged, outputs, 0.8)
    assert got["adopted"] is False
    assert got["reason"] == "below_tau"
    # r1 row one matches after fixed whitespace normalization; r1 row two and row three do not.
    assert got["candidates"][0]["numerator"] == 2
    assert got["candidates"][0]["denominator"] == 6


def test_missing_blank_or_duplicate_c0_lines_leave_denominator() -> None:
    text = "# x\n- row one: \n- row two: 1\n- row two: 2\n"
    rows = pllm_select.denominator_rows({1: text}, claims(), {1: []})
    assert rows == []
    # c01 is blank, c02 is duplicated, and c03 is absent; none may enter the denominator.
    assert "c01" not in {r["claim_id"] for r in rows}
    assert "c02" not in {r["claim_id"] for r in rows}


def test_duplicate_label_claims_leave_selection_numerator_and_denominator() -> None:
    dup_claims = [
        {"id": "c01", "label": "shared row", "template_line": "- first shared: ", "structure_type": "table_multi_row"},
        {"id": "c02", "label": "shared row", "template_line": "- second shared: ", "structure_type": "table_multi_row"},
        {"id": "c03", "label": "unique row", "template_line": "- unique: ", "structure_type": "table_multi_row"},
    ]
    text = "- first shared: same\n- second shared: same\n- unique: kept\n"
    rows = pllm_select.denominator_rows({1: text}, dup_claims, {1: []})
    assert [r["claim_id"] for r in rows] == ["c03"]
    cand = result({"shared row": "same", "unique row": "kept"})
    got = pllm_select.select_candidate({1: text}, dup_claims, {1: []}, {1: {1: cand}}, 0.5)
    assert got["candidates"][0]["numerator"] == 1
    assert got["candidates"][0]["denominator"] == 1


def test_pure_selection_performs_no_file_io(monkeypatch) -> None:
    def forbidden(*args, **kwargs):
        raise AssertionError("selection performed file IO")
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)
    reports = {1: report(), 2: report()}
    flagged = {1: [], 2: []}
    cand = result({"row one": "10 (2)", "row two": "4 (1)", "row three": "7 (0)"})
    got = pllm_select.select_candidate(reports, claims(), flagged, {1: {1: cand, 2: cand}}, 1.0)
    assert got["adopted"] is True


def test_selection_module_does_not_import_scorer_or_analysis() -> None:
    tree = ast.parse((PLLMDIR / "pllm_select.py").read_text(encoding="utf-8"))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(x.name for x in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    forbidden = [x for x in imported if "scorer" in x or "formal_analysis" in x]
    assert forbidden == []
    assert "compare_answer_v2" not in pllm_select.__dict__
    assert "truth" not in pllm_select.__dict__
