"""Synthetic rebuild and row-lock tests for P-LLM."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

from pllm_rebuild import audit_row_lock, rebuild_report  # noqa: E402


def claims() -> list[dict]:
    return [
        {"id": "c01", "label": "row one", "template_line": "- row one: "},
        {"id": "c02", "label": "row two", "template_line": "- row two: "},
        {"id": "c03", "label": "row three", "template_line": "- row three: "},
    ]


def c0(include_c02: bool = True) -> str:
    lines = ["# synthetic report", "", "- row one: 1 (0)"]
    if include_c02:
        lines.append("- row two: wrong")
    lines += ["- row three: 3 (2)", "trailing note"]
    return "\n".join(lines) + "\n"


def test_rebuild_replaces_only_flagged_line_and_passes_row_lock() -> None:
    rebuilt, audit = rebuild_report(c0(), claims(), ["c02"], {"row two": "2 (1)"}, True)
    assert "- row two: 2 (1)\n" in rebuilt
    assert "- row one: 1 (0)\n" in rebuilt
    assert "- row three: 3 (2)\n" in rebuilt
    assert "wrong" not in rebuilt
    assert audit["pass"] is True
    assert audit["unflagged_mismatch_count"] == 0


def test_rebuild_inserts_missing_flagged_line_at_canonical_position() -> None:
    rebuilt, audit = rebuild_report(c0(include_c02=False), claims(), ["c02"], {"row two": "2 (1)"}, True)
    rows = rebuilt.splitlines()
    assert rows.index("- row two: 2 (1)") == rows.index("- row one: 1 (0)") + 1
    assert rows.index("- row two: 2 (1)") == rows.index("- row three: 3 (2)") - 1
    assert audit["pass"] is True


def test_not_found_preserves_original_flagged_value() -> None:
    original = c0()
    rebuilt, audit = rebuild_report(original, claims(), ["c02"], {"row two": "找不到"}, True)
    assert rebuilt == original
    assert audit["pass"] is True


def test_not_adopted_is_byte_identical() -> None:
    original = c0()
    rebuilt, audit = rebuild_report(original, claims(), ["c02"], {"row two": "2 (1)"}, False)
    assert rebuilt == original
    assert audit["pass"] is True


def test_duplicate_label_claims_keep_c0_even_when_program_outputs_label() -> None:
    dup_claims = [
        {"id": "c01", "label": "shared row", "template_line": "- first shared: "},
        {"id": "c02", "label": "shared row", "template_line": "- second shared: "},
        {"id": "c03", "label": "unique row", "template_line": "- unique: "},
    ]
    original = "- first shared: original one\n- second shared: original two\n- unique: wrong\n"
    rebuilt, audit = rebuild_report(
        original,
        dup_claims,
        ["c01", "c02", "c03"],
        {"shared row": "DO NOT USE", "unique row": "fixed"},
        True,
    )
    assert "- first shared: original one\n" in rebuilt
    assert "- second shared: original two\n" in rebuilt
    assert "- unique: fixed\n" in rebuilt
    assert "DO NOT USE" not in rebuilt
    assert audit["pass"] is True


def test_row_lock_detects_unflagged_byte_change() -> None:
    original = c0()
    tampered = original.replace("- row one: 1 (0)", "- row one: 1  (0)")
    audit = audit_row_lock(original, tampered, claims(), ["c02"])
    assert audit["pass"] is False
    assert audit["unflagged_mismatch_count"] == 1
