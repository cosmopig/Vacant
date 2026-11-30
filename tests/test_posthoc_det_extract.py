"""Synthetic unit tests for post-hoc deterministic extraction rules v1.

Every entity, page, row, and value in this file is an artificial fixture rather
than task-bank content.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
MODULE_PATH = REPO / "ops" / "redo" / "audit" / "repair_formal_20261129" / "posthoc_deterministic_extract" / "extract.py"
spec = importlib.util.spec_from_file_location("posthoc_det_extract", MODULE_PATH)
assert spec is not None and spec.loader is not None
EX = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = EX
spec.loader.exec_module(EX)

SCORE_MODULE_PATH = REPO / "ops" / "redo" / "audit" / "repair_formal_20261129" / "posthoc_deterministic_extract" / "score.py"
score_spec = importlib.util.spec_from_file_location("posthoc_det_extract_score", SCORE_MODULE_PATH)
assert score_spec is not None and score_spec.loader is not None
SC = importlib.util.module_from_spec(score_spec)
sys.modules[score_spec.name] = SC
score_spec.loader.exec_module(SC)


def career_html(rows: list[tuple[str, str, str, str]]) -> str:
    body = "".join(
        f"<tr><th>{period}</th><td>{team}</td><td>{apps}</td><td>({goals})</td></tr>"
        for period, team, apps, goals in rows
    )
    return (
        "<html><body><table class=\"infobox infobox-table vcard\">"
        "<tr><th colspan=\"4\">Senior career*</th></tr>"
        "<tr><th>Years</th><td><b>Team</b></td><td><b>Apps</b></td><td><b>(Gls)</b></td></tr>"
        f"{body}"
        "</table></body></html>"
    )


def claim(label: str, cid: str = "c01") -> dict[str, str]:
    return {
        "id": cid,
        "entity": "Fixture Player",
        "label": label,
        "template_line": f"- Fixture Player — {label}: ",
        "source_page": "player-a.html",
        "structure_type": "table_multi_row",
    }


def test_table_row_parse_and_extract_selected_apps_goals_cells():
    html = career_html([
        ("2021–2022", "Other Club", "7", "1"),
        ("2022–2023", "→ Example Town (loan)", "11", "2"),
    ])
    parsed = EX.career_rows_from_html(html)
    assert parsed.has_career_table is True
    assert len(parsed.rows) == 2
    assert parsed.rows[1].label == "2022–2023 Example Town (loan) apps (goals)"

    out = EX.extract_value_from_career("2022–2023 Example Town (loan) apps (goals)", parsed)
    assert out["filled"] is True
    assert out["value"] == "11 (2)"


def test_page_not_in_pool_reason():
    rows = EX.extract_claims_from_pages(
        [claim("2022–2023 Example Town (loan) apps (goals)")],
        {"player-a.html": career_html([("2022–2023", "Example Town", "11", "2")])},
        set(),
    )
    assert rows[0]["filled"] is False
    assert rows[0]["unfilled_reason"] == "page_not_in_pool"


def test_table_parse_failed_reason_when_no_career_table():
    rows = EX.extract_claims_from_pages(
        [claim("2022–2023 Example Town apps (goals)")],
        {"player-a.html": "<html><body><table><tr><td>not</td><td>career</td></tr></table></body></html>"},
        {"player-a.html"},
    )
    assert rows[0]["filled"] is False
    assert rows[0]["unfilled_reason"] == "table_parse_failed"
    assert rows[0]["unfilled_detail"] == "career_table_header_not_found"


def test_ambiguous_multi_row_reason_for_same_label_without_ordinal():
    html = career_html([
        ("2023", "→ Example Town (loan)", "9", "7"),
        ("2023", "→ Example Town (loan)", "7", "5"),
    ])
    rows = EX.extract_claims_from_pages(
        [claim("2023 Example Town (loan) apps (goals)")],
        {"player-a.html": html},
        {"player-a.html"},
    )
    assert rows[0]["filled"] is False
    assert rows[0]["unfilled_reason"] == "ambiguous_multi_row"
    assert rows[0]["unfilled_detail"] == "candidate_rows:2"


def test_numeric_ordinal_selects_that_occurrence_in_page_order():
    html = career_html([
        ("2023", "→ Example Town (loan)", "9", "7"),
        ("2023", "→ Example Town (loan)", "7", "5"),
    ])
    rows = EX.extract_claims_from_pages(
        [claim("2023 Example Town (loan) apps (goals) (2)")],
        {"player-a.html": html},
        {"player-a.html"},
    )
    assert rows[0]["filled"] is True
    assert rows[0]["value"] == "7 (5)"


def test_unmatched_row_is_other_not_parse_failure():
    html = career_html([("2022–2023", "Example Town", "11", "2")])
    rows = EX.extract_claims_from_pages(
        [claim("2024–2025 Example Town apps (goals)")],
        {"player-a.html": html},
        {"player-a.html"},
    )
    assert rows[0]["filled"] is False
    assert rows[0]["unfilled_reason"] == "other"
    assert rows[0]["unfilled_detail"] == "row_not_found"


def replacement_claim(cid: str, label: str) -> dict[str, str]:
    return {
        "id": cid,
        "entity": "Fixture Entity",
        "label": label,
        "template_line": f"- Fixture Entity — {label}: ",
    }


def replacement_claims() -> list[dict[str, str]]:
    return [
        replacement_claim("c01", "2021 Alpha Club apps (goals)"),
        replacement_claim("c02", "2022 Beta Club apps (goals)"),
        replacement_claim("c03", "2023 Gamma Club apps (goals)"),
    ]


def test_eb_replacement_changes_only_flagged_line_and_preserves_other_lines():
    claims = replacement_claims()
    original = (
        "header exact text\n"
        "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)\n"
        "middle exact text\n"
        "- Fixture Entity — 2022 Beta Club apps (goals): 2 (1)\n"
        "- Fixture Entity — 2023 Gamma Club apps (goals): \n"
    )
    replaced, actions = SC.replace_flagged_lines_with_extracted(
        original,
        claims,
        ["c02"],
        {"c02": "7 (3)"},
    )
    assert replaced == (
        "header exact text\n"
        "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)\n"
        "middle exact text\n"
        "- Fixture Entity — 2022 Beta Club apps (goals): 7 (3)\n"
        "- Fixture Entity — 2023 Gamma Club apps (goals): \n"
    )
    assert actions["c02"] == {
        "target_present": True,
        "extraction_available": True,
        "replaced": True,
        "restored_missing": False,
    }


def test_eb_unavailable_extraction_preserves_original_flagged_value():
    claims = replacement_claims()
    original = "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)\n"
    replaced, actions = SC.replace_flagged_lines_with_extracted(original, claims, ["c01"], {})
    assert replaced == original
    assert actions["c01"]["target_present"] is True
    assert actions["c01"]["extraction_available"] is False
    assert actions["c01"]["replaced"] is False


def test_eb_restores_missing_flagged_line_only_when_extraction_exists():
    claims = replacement_claims()
    original = (
        "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)\n"
        "- Fixture Entity — 2023 Gamma Club apps (goals): 4 (2)\n"
    )
    replaced, actions = SC.replace_flagged_lines_with_extracted(
        original,
        claims,
        ["c02", "c03"],
        {"c02": "7 (3)"},
    )
    assert replaced == original + "- Fixture Entity — 2022 Beta Club apps (goals): 7 (3)\n"
    assert actions["c02"]["restored_missing"] is True
    assert actions["c02"]["replaced"] is True
    assert actions["c03"]["restored_missing"] is False
    assert actions["c03"]["replaced"] is False


def test_eb_missing_restore_separates_final_unterminated_line():
    claims = replacement_claims()
    original = "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)"
    replaced, actions = SC.replace_flagged_lines_with_extracted(
        original,
        claims,
        ["c02"],
        {"c02": "7 (3)"},
    )
    assert replaced == (
        "- Fixture Entity — 2021 Alpha Club apps (goals): 1 (0)\n"
        "- Fixture Entity — 2022 Beta Club apps (goals): 7 (3)\n"
    )
    assert actions["c02"]["restored_missing"] is True


def test_eb_duplicate_flagged_ids_are_rejected():
    try:
        SC.replace_flagged_lines_with_extracted("", replacement_claims(), ["c01", "c01"], {})
    except ValueError as exc:
        assert "duplicates" in str(exc)
    else:
        raise AssertionError("duplicate flagged ids were not rejected")
