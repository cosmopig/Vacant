"""Synthetic bwrap tests for P-LLM; skipped when bubblewrap is unavailable."""
from __future__ import annotations

import shutil
import socket
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

from pllm_sandbox import run_candidate, run_sandbox_selftest, validate_stdlib_imports  # noqa: E402


def require_bwrap() -> None:
    if not shutil.which("bwrap"):
        pytest.skip("bwrap unavailable")


def write_fixture(tmp_path: Path) -> tuple[Path, Path]:
    page = tmp_path / "page.html"
    page.write_text("<html><table><tr><td>2020</td><td>Team</td><td>3</td><td>(1)</td></tr></table></html>", encoding="utf-8")
    cand = tmp_path / "candidate.py"
    cand.write_text("def extract_rows(page_html, row_labels):\n    return {x: ('3 (1)' if '2020' in page_html else '找不到') for x in row_labels}\n", encoding="utf-8")
    return page, cand


def test_candidate_executes_in_sandbox_and_reads_assigned_page(tmp_path) -> None:
    require_bwrap()
    page, cand = write_fixture(tmp_path)
    got = run_candidate(cand, [page], ["x"], tmp_path / "out", work_parent=tmp_path)
    assert got["ok"] is True
    assert got["merged"] == {"x": "3 (1)"}


def test_non_stdlib_import_is_rejected_before_execution(tmp_path) -> None:
    require_bwrap()
    page, cand = write_fixture(tmp_path)
    cand.write_text("import numpy\ndef extract_rows(page_html, row_labels):\n    return {}\n", encoding="utf-8")
    got = run_candidate(cand, [page], ["x"], tmp_path / "out", work_parent=tmp_path)
    assert got["ok"] is False
    assert got["sandbox_status"] == "rejected_before_execution"
    assert "non_stdlib_import:numpy" in got["import_errors"]


def test_import_validator_accepts_standard_library() -> None:
    ok, errors = validate_stdlib_imports("import re\nfrom html.parser import HTMLParser\ndef extract_rows(page_html, row_labels):\n    return {}\n")
    assert ok is True
    assert errors == []


def test_sandbox_positive_and_negative_controls(tmp_path) -> None:
    require_bwrap()
    page, _cand = write_fixture(tmp_path)
    secret = tmp_path / "secret_manifest.json"
    secret.write_text("{}\n", encoding="utf-8")
    other = tmp_path / "other_private"
    other.mkdir()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    try:
        got = run_sandbox_selftest(page, {"answer_key_manifest": secret, "private_other_location": other}, tmp_path / "ctl", work_parent=tmp_path, network_targets=[("127.0.0.1", port)])
    finally:
        listener.close()
    assert got["ok"] is True
    assert got["checks"]["positive_assigned_page_readable"] is True
    assert got["checks"]["answer_key_manifest"] is True
    assert got["checks"]["private_other_location"] is True
    assert got["checks"]["negative_network_unreachable"] is True
    assert got["checks"]["negative_mounted_page_not_writable"] is True
    assert got["checks"]["negative_environment_not_inherited"] is True


def test_conflicting_nonempty_page_values_merge_to_not_found(tmp_path) -> None:
    require_bwrap()
    page1 = tmp_path / "a.html"
    page2 = tmp_path / "b.html"
    page1.write_text("one", encoding="utf-8")
    page2.write_text("two", encoding="utf-8")
    cand = tmp_path / "conflict.py"
    cand.write_text("def extract_rows(page_html, row_labels):\n    return {x: ('1' if 'one' in page_html else '2') for x in row_labels}\n", encoding="utf-8")
    got = run_candidate(cand, [page1, page2], ["x"], tmp_path / "out_conflict", work_parent=tmp_path)
    assert got["ok"] is True
    assert got["merged"] == {"x": "找不到"}
