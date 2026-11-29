from __future__ import annotations

import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from ops.redo.analysis.c0_fetch_tokens import analyze_c0_session, is_fetch_tool_call, source_host_for  # noqa: E402


def write_session(path: pathlib.Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def assistant(inp: int, out: int, calls: list[dict] | None = None) -> dict:
    return {"type": "message", "message": {"role": "assistant", "usage": {"input": inp, "output": out}, "content": calls or []}}


def test_bash_curl_to_source_host_is_fetch():
    host = source_host_for("set_A01", 1)
    call = {"type": "toolCall", "name": "bash", "arguments": {"command": f"curl -s http://{host}/index.html"}}
    assert is_fetch_tool_call(call, host)


def test_bash_curl_other_host_and_plain_read_are_not_fetch():
    host = source_host_for("set_A01", 1)
    assert not is_fetch_tool_call({"type": "toolCall", "name": "bash", "arguments": {"command": "curl -s http://other.example/"}} , host)
    assert not is_fetch_tool_call({"type": "toolCall", "name": "read", "arguments": {"path": "report.md"}}, host)


def test_webpage_tool_requires_source_host():
    host = source_host_for("set_A01", 1)
    good = {"type": "toolCall", "name": "web_fetch", "arguments": {"url": f"http://{host}/p1.html"}}
    bad = {"type": "toolCall", "name": "web_fetch", "arguments": {"url": "http://other.example/p1.html"}}
    assert is_fetch_tool_call(good, host)
    assert not is_fetch_tool_call(bad, host)


def test_cumulative_tokens_stop_at_last_fetch_turn(tmp_path):
    host = source_host_for("set_A01", 1)
    fetch = {"type": "toolCall", "name": "bash", "arguments": {"command": f"curl -s http://{host}/index.html"}}
    path = tmp_path / "s.jsonl"
    write_session(path, [
        assistant(10, 2, [fetch]),
        assistant(20, 3, [fetch]),
        assistant(30, 4),
    ])
    got = analyze_c0_session(path, host)
    assert got["computable"] is True
    assert got["last_fetch_turn"] == 2
    assert got["cumulative_input_tokens_at_last_fetch"] == 30
    assert got["cumulative_output_tokens_at_last_fetch"] == 5
    assert got["c0_fetch_tokens"] == 35


def test_missing_usage_before_last_fetch_marks_uncomputable(tmp_path):
    host = source_host_for("set_A01", 1)
    fetch = {"type": "toolCall", "name": "bash", "arguments": {"command": f"wget -qO- http://{host}/index.html"}}
    path = tmp_path / "s.jsonl"
    write_session(path, [
        {"type": "message", "message": {"role": "assistant", "content": []}},
        assistant(20, 3, [fetch]),
    ])
    got = analyze_c0_session(path, host)
    assert got["computable"] is False
    assert "usage_missing_at_or_before_last_fetch" in got["reasons"]
    assert got["c0_fetch_tokens"] is None


def test_no_fetch_marks_uncomputable(tmp_path):
    host = source_host_for("set_A01", 1)
    path = tmp_path / "s.jsonl"
    write_session(path, [assistant(1, 1)])
    got = analyze_c0_session(path, host)
    assert got["computable"] is False
    assert "no_source_host_fetch_tool_call" in got["reasons"]
