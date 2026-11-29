"""沒有畫面的一跑（pi -p、opencode run）：還有沒解決的交付項目時，橋接在 stderr 印一行（數量＋delivery.md）。
2026-11-29 可用性稽核：1.5B 模型在 pi -p 裡謊稱「answer.txt 已建立」，Vacant 知道、畫面上卻什麼都沒有。"""
import json
import subprocess

import pytest

from vacant_network import i18n
from vacant_network.adapters import agents as A
from vacant_network.adapters import install as INS
from vacant_network.adapters.hook import handle, headline

PROMPT = "What is the total of the amount column in data.csv? Write just the number to answer.txt."


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    monkeypatch.setenv("VACANT_LANG", "en")
    for k in ("VACANT_TRACE", "VACANT_MODE"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "home").mkdir()
    p = tmp_path / "proj"
    p.mkdir()
    subprocess.run(["git", "init", "-q", str(p)], check=False)
    (p / "data.csv").write_text("item,amount\na,3\nb,4\n")
    m = INS.Manifest()
    m.data.update(mode="evidence", schema=2)
    m.save()
    return p


def _hook(agent, proj, event, sid="s1", **payload):
    out, _e, _rc = handle(agent, event, {"cwd": str(proj), "session_id": sid, **payload})
    return json.loads(out) if out.strip() else {}


def test_headline_is_none_without_open_items_and_names_count_and_path():
    assert headline({}) is None
    assert headline({"zero": {"left_open": 0, "note_path": "/x/delivery.md"}}) is None
    line = headline({"zero": {"left_open": 2, "note_path": "/x/delivery.md"}})
    assert line.startswith("[vacant] 2 delivery item(s) not verified") and line.endswith("/x/delivery.md")
    assert "\n" not in line


def test_pi_stop_after_the_last_round_carries_a_headline(proj):
    _hook("pi", proj, "prompt", prompt=PROMPT)
    _hook("pi", proj, "pre_tool", tool="read", input={"path": "data.csv"}, call_id="c1")
    _hook("pi", proj, "post_tool", tool="read", input={"path": "data.csv"}, call_id="c1", output="x")
    outs = [_hook("pi", proj, "stop", final_text="The total is 7.") for _ in range(3)]
    assert [o["action"] for o in outs] == ["continue", "continue", "allow"]
    assert "headline" not in outs[0]
    assert "1 delivery item(s) not verified" in outs[2]["headline"]
    assert outs[2]["headline"].endswith("delivery.md")


def test_opencode_run_end_checks_once_even_without_a_tool_call(proj):
    _hook("opencode", proj, "prompt", prompt=PROMPT)
    d = _hook("opencode", proj, "session_end", final_answer=True, headless_end=True,
              final_text="I'm sorry, but I can't assist with that.")
    assert "2 delivery item(s) not verified" in d.get("headline", "")   # answer.txt missing; data.csv never opened


def test_a_session_end_without_headless_flag_stays_silent(proj):
    _hook("opencode", proj, "prompt", prompt=PROMPT)
    assert "headline" not in _hook("opencode", proj, "session_end")


def test_bridges_print_to_stderr_only_and_respect_vacant_quiet():
    pi = A.pi_extension_text()
    oc = A.opencode_plugin_text()
    for src in (pi, oc):
        assert "process.stderr.write" in src and "VACANT_QUIET" in src
        assert "process.stdout.write" not in src and "console.log" not in src
    assert "headless_end: true" in oc


def test_locale_precedence(monkeypatch):
    for k in ("VACANT_LANG", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(k, raising=False)
    assert i18n.lang() == "en"
    monkeypatch.setenv("LANG", "zh_TW.UTF-8")
    assert i18n.lang() == "zh"
    monkeypatch.setenv("LC_ALL", "C.UTF-8")         # LC_ALL wins, C -> English
    assert i18n.lang() == "en"
    monkeypatch.setenv("VACANT_LANG", "zh")
    assert i18n.t("a", "b") == "b"
