"""redo.py 的 void 判定回歸測試（2026-12-06，confirm5 補充 05）。

缺陷：`INFRA_RE_DEFAULT` 整段用 re.I，`ENOTFOUND` 命中「ModuleNotFoundError: No module named 'solution'」，
P 臂真的有跑的嘗試被判成 void、被 harness 整次重跑（只偏向 P）。這裡守住：
- 那一句（以及其他 agent 的正常錯誤字串）不判 void；
- 真的連線錯誤（ECONNREFUSED 等）照樣判 void；
- void 判定照預註冊的定義：工作區沒動且 0 次模型回應，或做到一半的最後錯誤是連線類錯誤。
"""
from __future__ import annotations

import importlib.util
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
REDO = ROOT / "ops" / "redo" / "redo.py"


def _load():
    spec = importlib.util.spec_from_file_location("redo_infra_re", REDO)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


redo = _load()
RX = re.compile(redo.INFRA_RE_DEFAULT)

MODULE_NOT_FOUND = ("Traceback (most recent call last):\n  File \"<frozen importlib._bootstrap>\", line 488, in "
                    "_call_with_frames_removed\nModuleNotFoundError: No module named 'solution'\n"
                    "[vacant do] pi: tests could not be loaded: ModuleNotFoundError: No module named 'solution'")


@pytest.mark.parametrize("text", [
    MODULE_NOT_FOUND,
    "FileNotFoundError: [Errno 2] No such file or directory: 'solution.py'",
    "KeyError: 'notfound'",
    "error: model output did not contain a final answer",
    "AssertionError: expected 5, got 4",
])
def test_agent_errors_are_not_infra_markers(text):
    assert RX.search(text) is None, text


@pytest.mark.parametrize("text", [
    "Error: connect ECONNREFUSED 127.0.0.1:1234",
    "getaddrinfo ENOTFOUND lms1004",
    "read ECONNRESET",
    "TypeError: fetch failed",
    "Connection error.",
    "502 Bad Gateway",
    "model 'gemma-4-12b-it-qat' not loaded",
])
def test_connection_errors_are_infra_markers(text):
    assert RX.search(text) is not None, text


def test_module_not_found_with_model_calls_is_not_void():
    """confirm5 的情況本身：P 跑滿 3 次沒過、工作區沒動、尾端有那一句。"""
    assert redo.infra_void_reason({}, changed=False, usage=None, tail=MODULE_NOT_FOUND, infra_re=RX) is None
    assert redo.infra_void_reason({}, changed=False, usage={"calls": 12, "final_error": None},
                                  tail=MODULE_NOT_FOUND, infra_re=RX) is None


def test_econnrefused_is_void():
    assert redo.infra_void_reason({}, changed=False, usage=None,
                                  tail="Error: connect ECONNREFUSED 127.0.0.1:1234", infra_re=RX) == "infra_marker"
    assert redo.infra_void_reason({}, changed=True, usage={"calls": 3, "final_error": "connect ECONNREFUSED"},
                                  tail="", infra_re=RX) == "model_died_mid_run"


def test_prereg_definition_zero_calls_and_spawn_error():
    assert redo.infra_void_reason({}, changed=False, usage={"calls": 0}, tail="", infra_re=RX) == "no_model_calls"
    assert redo.infra_void_reason({"spawn_error": "spawn_failed"}, changed=False, usage=None, tail="",
                                  infra_re=RX) == "spawn_failed"


def test_marker_in_tail_with_successful_calls_is_not_void():
    """有成功的模型呼叫、最後一則也不是連線錯誤：尾端出現連線字串（例如 agent 自己的程式印的）不算 void。"""
    assert redo.infra_void_reason({}, changed=False, usage={"calls": 7, "final_error": None},
                                  tail="ECONNREFUSED printed by the agent's own test script", infra_re=RX) is None


def test_no_global_ignorecase_in_compile():
    src = REDO.read_text(encoding="utf-8")
    assert 'agent.get("infra_re", INFRA_RE_DEFAULT), re.I)' not in src
