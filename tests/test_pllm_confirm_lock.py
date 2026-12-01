"""Confirmation-set lock tests with synthetic freeze documents."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

from pllm_run import confirm_lock_error, prereg_status_is_frozen  # noqa: E402

PARAMS = {"k": 2, "temperature": 0.7, "tau": 0.8, "prompt_version": "v1"}


def test_prereg_draft_is_not_frozen() -> None:
    assert prereg_status_is_frozen("- 文件狀態：**草稿，未凍結**。x\n") is False
    err = confirm_lock_error("- 文件狀態：**草稿，未凍結**。\n", PARAMS, groups=[], **PARAMS)
    assert err == "preregistration status is not frozen"


def test_prereg_frozen_status_and_exact_params_pass() -> None:
    text = "- 文件狀態：**凍結**。其餘文字\n"
    assert prereg_status_is_frozen(text) is True
    assert confirm_lock_error(text, PARAMS, groups=[], **PARAMS) is None


def test_missing_or_mismatched_frozen_params_refuse() -> None:
    text = "- 文件狀態：**凍結**。\n"
    assert confirm_lock_error(text, None, groups=[], **PARAMS) == "FROZEN_PARAMS.json is missing"
    bad = dict(PARAMS, tau=0.7)
    assert confirm_lock_error(text, bad, groups=[], **PARAMS) == "frozen parameter mismatch: tau"


def test_group_subset_must_match_freeze() -> None:
    text = "- 文件狀態：**凍結**。\n"
    doc = dict(PARAMS, groups=["set_01"])
    assert confirm_lock_error(text, doc, groups=["set_01"], **PARAMS) is None
    assert confirm_lock_error(text, doc, groups=["set_02"], **PARAMS) == "frozen parameter mismatch: groups"


def test_status_heading_line_is_skipped():
    # 2026-12-01: the frozen prereg has a heading containing 文件狀態 before the status bullet.
    import importlib, sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "ops/redo/audit/pllm_repairer_20261130"))
    R = importlib.import_module("pllm_run")
    assert R.prereg_status_is_frozen("## 〇、文件狀態與效力\n- 文件狀態：凍結（x）")
    assert not R.prereg_status_is_frozen("## 〇、文件狀態與效力\n- 文件狀態：**草稿，未凍結**")
