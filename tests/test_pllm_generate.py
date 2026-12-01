"""Synthetic generation-helper tests for P-LLM."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

from pllm_common import claim_row_labels  # noqa: E402
from pllm_generate import extract_python_source, normalized_usage  # noqa: E402


def test_extract_python_source_accepts_single_python_block() -> None:
    text = "```python\ndef extract_rows(page_html, row_labels):\n    return {}\n```\n"
    got = extract_python_source(text)
    assert got is not None
    assert "def extract_rows" in got


def test_extract_python_source_rejects_prose_without_function() -> None:
    assert extract_python_source("I cannot write that function.") is None


def test_usage_cache_fields_stay_unknown_not_zero() -> None:
    got = normalized_usage({"usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}})
    assert got["input"] == 3
    assert got["output"] == 2
    assert got["cache_creation"] is None
    assert got["cache_read"] is None


def test_duplicate_row_labels_are_deduplicated_in_first_seen_order() -> None:
    rows = [
        {"label": "shared row"},
        {"label": "unique row"},
        {"label": "shared row"},
        {"label": "later row"},
        {"label": "unique row"},
    ]
    assert claim_row_labels(rows) == ["shared row", "unique row", "later row"]
