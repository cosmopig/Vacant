"""Phase 3 tests: signed subagent lifecycle, step↔subagent links, inter-agent message
sender/recipient, review checks (N checked / M passed), delivery note links, and step_start.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
from typing import Any

import pytest

from vacant_network import audit_export, retention, watch
from vacant_network.adapters import hook
from vacant_network.intake import keys
from vacant_network.trace import capture, decode as D, zerostop
from vacant_network.trace.recorder import Actor, Recorder


@pytest.fixture()
def env(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    vh = tmp_path / "vh"
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("VACANT_HOME", str(vh))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_TRACE", "1")
    monkeypatch.setenv("VACANT_STEP_START_WATCHER", "0")
    keys.init_local()
    return tmp_path


def _proj(env: pathlib.Path, name: str = "proj") -> pathlib.Path:
    p = env / name
    p.mkdir(parents=True, exist_ok=True)
    return p


# ── 1. 子 agent 生命週期上鏈 ─────────────────────────────────────────────

def test_subagent_lifecycle_claude_codex_opencode_pi(env: pathlib.Path) -> None:
    p = _proj(env)
    # Claude Code SubagentStart / SubagentStop
    capture.observe("claude", "SubagentStart", {
        "session_id": "S1", "agent_id": "ca1", "agent_type": "Explore",
    }, cwd=str(p))
    capture.observe("claude", "SubagentStop", {
        "session_id": "S1", "agent_id": "ca1", "agent_type": "Explore",
        "reason": "completed", "last_assistant_message": "Found 3 files.",
    }, cwd=str(p))

    # Codex SubagentStart / SubagentStop
    capture.observe("codex", "SubagentStart", {
        "session_id": "S2", "agent_id": "cx1", "agent_type": "worker",
    }, cwd=str(p))
    capture.observe("codex", "SubagentStop", {
        "session_id": "S2", "agent_id": "cx1", "agent_type": "worker",
        "stop_reason": "done", "last_assistant_message": "Patched ok.",
    }, cwd=str(p))

    # OpenCode child session
    capture.observe("opencode", "subagent_start", {
        "session_id": "oc-child-1", "parent_session_id": "oc-root", "root_session_id": "oc-root",
    }, cwd=str(p))
    capture.observe("opencode", "subagent_stop", {
        "session_id": "oc-child-1", "parent_session_id": "oc-root", "root_session_id": "oc-root",
        "reason": "idle", "report": "OpenCode child summary.",
    }, cwd=str(p))

    # pi child process
    capture.observe("pi", "subagent_start", {
        "session_id": "pi-child-1", "parent_session_id": "pi-root",
        "task": "Check README.md",
    }, cwd=str(p))
    capture.observe("pi", "subagent_stop", {
        "session_id": "pi-child-1", "parent_session_id": "pi-root",
        "reason": "quit", "report": "README.md checked.",
    }, cwd=str(p))

    rec = Recorder(p)
    ok, why = rec.verify(keys.Trust.load())
    assert ok, why

    subs = [e for e in rec.events() if e.get("type") == "subagent"]
    assert len(subs) == 8

    # Claude start has no task text -> None + sources["task"] == "unavailable"
    c_start = subs[0]
    assert c_start["phase"] == "start" and c_start["agent_id"] == "ca1"
    assert c_start["task_blob"] is None and c_start["task_bytes"] is None
    assert c_start["sources"]["task"] == "unavailable"

    # Claude stop has report stored as blob (not inline) + byte length
    c_stop = subs[1]
    assert c_stop["phase"] == "stop" and c_stop["reason"] == "completed"
    assert c_stop["report_bytes"] == len(b"Found 3 files.")
    assert rec.blobs.get(c_stop["report_blob"]) == b"Found 3 files."

    # pi start has task stored as blob + byte length
    pi_start = subs[6]
    assert pi_start["phase"] == "start" and pi_start["parent_session_id"] == "pi-root"
    assert pi_start["task_bytes"] == len(b"Check README.md")
    assert rec.blobs.get(pi_start["task_blob"]) == b"Check README.md"

    # Decode verifies & exposes subagent rows
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert d["verify"]["ok"]
    sub_rows = [r for r in d["events"] if r["type"] == "subagent"]
    assert len(sub_rows) == 8
    assert sub_rows[1]["subagent"]["report_bytes"] == len(b"Found 3 files.")
    assert d["signed_live"]["running_subagents"] == []


# ── 2. 派工步驟 ↔ 子 agent 對應上鏈 ──────────────────────────────────────

def test_dispatch_step_to_subagent_linking_and_ambiguous_no_guess(env: pathlib.Path) -> None:
    p = _proj(env)
    rec = Recorder(p)

    # Case A: Claude single pending Task call -> uniquely matched on chain
    capture.observe("claude", "PreToolUse", {
        "session_id": "S1", "tool_use_id": "tu-1", "tool_name": "Agent",
        "tool_input": {"description": "scan repo", "subagent_type": "Explore"},
    }, cwd=str(p))
    capture.observe("claude", "SubagentStart", {
        "session_id": "S1", "agent_id": "a1", "agent_type": "Explore",
    }, cwd=str(p))
    capture.observe("claude", "PostToolUse", {
        "session_id": "S1", "tool_use_id": "tu-1", "tool_name": "Agent",
        "tool_input": {"description": "scan repo"}, "tool_response": "done",
    }, cwd=str(p))
    capture.observe("claude", "SubagentStop", {
        "session_id": "S1", "agent_id": "a1", "agent_type": "Explore",
    }, cwd=str(p))

    # Case B: Claude two concurrent pending Agent calls -> ambiguous, MUST NOT guess
    capture.observe("claude", "PreToolUse", {
        "session_id": "S1", "tool_use_id": "tu-2", "tool_name": "Agent",
        "tool_input": {"description": "job A"},
    }, cwd=str(p))
    capture.observe("claude", "PreToolUse", {
        "session_id": "S1", "tool_use_id": "tu-3", "tool_name": "Agent",
        "tool_input": {"description": "job B"},
    }, cwd=str(p))
    capture.observe("claude", "SubagentStart", {
        "session_id": "S1", "agent_id": "a_ambig", "agent_type": "Explore",
    }, cwd=str(p))

    # Case C: OpenCode parentID -> linked under root session on chain
    capture.observe("opencode", "subagent_start", {
        "session_id": "oc-c1", "parent_session_id": "oc-r1", "root_session_id": "oc-r1",
    }, cwd=str(p))

    # Case D: pi link_child -> matched by task text and recorded on prompt + parent step
    capture.observe("pi", "pre_tool", {
        "session_id": "pi-r1", "call_id": "pi-call-1", "tool": "subagent",
        "input": {"task": "Inspect build.py for errors", "agent": "scout"},
    }, cwd=str(p))
    capture.observe("pi", "prompt", {
        "session_id": "pi-c1", "parent_session_id": "pi-r1",
        "prompt": "Inspect build.py for errors",
    }, cwd=str(p))
    capture.observe("pi", "post_tool", {
        "session_id": "pi-r1", "call_id": "pi-call-1", "tool": "subagent",
        "input": {"task": "Inspect build.py for errors", "agent": "scout"},
        "output": "ok",
    }, cwd=str(p))

    # Delete unsigned state.json to prove agent_tree works purely from signed chain!
    rec.state_path.unlink()

    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert d["verify"]["ok"]

    by_sess = {s["session"]: s for s in d["agents"]}
    # Claude: a1 is under main; a_ambig is in unknown_parent (not guessed!)
    cl = by_sess["claude:S1"]
    assert [c["agent"] for c in cl["main"]["children"]] == ["a1"]
    assert cl["main"]["children"][0]["spawned_by"] == "tu-1"
    assert [c["agent"] for c in cl["unknown_parent"]] == ["a_ambig"]
    assert cl["unknown_parent"][0]["spawned_by"] is None

    # Verify parent step itself carries spawned_agent on chain
    step_tu1 = next(e for e in rec.events() if e.get("type") == "step" and e.get("step") == "tu-1")
    assert step_tu1.get("spawned_agent") == "a1"

    # Verify ambiguous subagent event explicitly marks source as "ambiguous"
    ev_ambig = next(e for e in rec.events() if e.get("type") == "subagent" and e.get("agent_id") == "a_ambig")
    assert ev_ambig["spawned_by"] is None
    assert ev_ambig["sources"]["spawned_by"] == "ambiguous"

    # OpenCode: oc-c1 linked under main via parent_session_id
    oc = by_sess["opencode:oc-r1"]
    assert [c["agent"] for c in oc["main"]["children"]] == ["oc-c1"]
    assert oc["unknown_parent"] == []

    # pi: pi-c1 linked under main via pi-call-1
    pi_tree = by_sess["pi:pi-r1"]
    assert [c["agent"] for c in pi_tree["main"]["children"]] == ["pi-c1"]
    assert pi_tree["main"]["children"][0]["spawned_by"] == "pi-call-1"


# ── 3. agent 之間訊息的寄件方／收件方 ───────────────────────────────────

def test_inter_agent_message_sender_and_recipient(env: pathlib.Path) -> None:
    p = _proj(env)
    # Regular user prompt -> no sender/recipient
    capture.observe("claude", "UserPromptSubmit", {
        "session_id": "S1", "prompt": "Please summarize README.md",
    }, cwd=str(p))

    # Claude task-notification (subagent_result)
    capture.observe("claude", "UserPromptSubmit", {
        "session_id": "S1",
        "prompt": "<task-notification><task-id>a7</task-id><tool-use-id>tu-9</tool-use-id><summary>Done</summary></task-notification>",
    }, cwd=str(p))

    # Claude teammate-message (other_actor)
    capture.observe("claude", "UserPromptSubmit", {
        "session_id": "S1",
        "prompt": '<teammate-message teammate_id="stats" summary="totals">Total is 42</teammate-message>',
    }, cwd=str(p))

    # Claude cross-session-message (other_actor)
    capture.observe("claude", "UserPromptSubmit", {
        "session_id": "S1",
        "prompt": '<cross-session-message from="uds:peer-7" from-name="reviewer">LGTM</cross-session-message>',
    }, cwd=str(p))

    # parent_agent prompt to Codex subagent
    capture.observe("codex", "UserPromptSubmit", {
        "session_id": "S1", "agent_id": "cx-sub", "prompt": "Run tests",
    }, cwd=str(p))

    rec = Recorder(p)
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert d["verify"]["ok"]
    prows = [r for r in d["events"] if r["type"] == "prompt"]
    assert len(prows) == 5

    # 0: user prompt has no sender/recipient
    assert "sender" not in prows[0] and "recipient" not in prows[0]

    # 1: task-notification
    assert prows[1]["prompt_source"] == "subagent_result"
    assert prows[1]["sender"] == {
        "role": "subagent", "agent": "a7", "tool_use_id": "tu-9", "source": "task_notification",
    }
    assert prows[1]["recipient"]["platform"] == "claude" and prows[1]["recipient"]["session"] == "S1"

    # 2: teammate-message
    assert prows[2]["prompt_source"] == "other_actor"
    assert prows[2]["sender"]["role"] == "teammate" and prows[2]["sender"]["id"] == "stats"

    # 3: cross-session-message
    assert prows[3]["prompt_source"] == "other_actor"
    assert prows[3]["sender"]["role"] == "peer_session"
    assert prows[3]["sender"]["id"] == "uds:peer-7"
    assert prows[3]["sender"]["name"] == "reviewer"

    # 4: parent_agent
    assert prows[4]["prompt_source"] == "parent_agent"
    assert prows[4]["sender"]["role"] == "parent"
    assert prows[4]["recipient"]["agent"] == "cx-sub"


# ── 4 & 5. review 查核項目（查 N 過 M）與交件說明連結 ───────────────────

def test_review_checks_and_delivery_note_link(env: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(zerostop, "_run_child", zerostop.check)
    p = _proj(env)
    (p / "data.csv").write_text("item,val\na,100\n", encoding="utf-8")
    rec = Recorder(p)
    a = Actor("claude", "S1")
    rec.prompt("Read data.csv and write report.md with the value.", session="S1")

    # Round 1: write report.md with unsourced value & without reading data.csv -> send back
    rec.pre("s1", a, "Write", {"file_path": str(p / "report.md")})
    (p / "report.md").write_text("Result: 9999\n", encoding="utf-8")
    rec.post("s1", a, "Write", {"file_path": str(p / "report.md")}, "ok")
    act1, _, _ = zerostop.stop("claude", "S1", str(p), "Done.", mode="evidence")
    assert act1 == "continue"

    # Round 2: read data.csv and fix report.md -> allow
    rec.pre("s2", a, "Read", {"file_path": str(p / "data.csv")})
    rec.post("s2", a, "Read", {"file_path": str(p / "data.csv")}, "item,val\na,100\n")
    rec.pre("s3", a, "Write", {"file_path": str(p / "report.md")})
    (p / "report.md").write_text("Result: 100\n", encoding="utf-8")
    rec.post("s3", a, "Write", {"file_path": str(p / "report.md")}, "ok")
    act2, _, _ = zerostop.stop("claude", "S1", str(p), "Fixed report.md.", mode="evidence")
    assert act2 == "allow"

    # Verify delivery.md / delivery.json hashes match the signed review event!
    revs = [e for e in rec.events() if e.get("type") == "review"]
    assert len(revs) == 2
    r1, r2 = revs[0], revs[1]
    assert r1["checks_summary"]["total"] > 0
    assert r1["checks_summary"]["failed"] >= 1
    assert r1["checks_summary"]["passed"] + r1["checks_summary"]["failed"] == r1["checks_summary"]["total"]

    assert r2["checks_summary"]["total"] > 0
    assert r2["checks_summary"]["failed"] == 0
    assert r2["checks_summary"]["passed"] == r2["checks_summary"]["total"]

    md_bytes = (rec.dir / "delivery.md").read_bytes()
    js_bytes = (rec.dir / "delivery.json").read_bytes()
    assert r2["delivery"]["file"] == "delivery.md"
    assert r2["delivery"]["md_blob"] == hashlib.sha256(md_bytes).hexdigest()
    assert r2["delivery"]["md_bytes"] == len(md_bytes)
    assert r2["delivery"]["json_blob"] == hashlib.sha256(js_bytes).hexdigest()
    assert r2["delivery"]["json_bytes"] == len(js_bytes)
    assert rec.blobs.get(r2["delivery"]["md_blob"]) == md_bytes
    assert rec.blobs.get(r2["delivery"]["json_blob"]) == js_bytes

    # Decode exposes N checked / M passed & delivery link
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert d["verify"]["ok"]
    t = d["turns"][0]
    assert t["check_summary"]["checks_total"] == r2["checks_summary"]["total"]
    assert t["check_summary"]["checks_passed"] == r2["checks_summary"]["passed"]
    assert t["check_summary"]["checks_failed"] == 0
    assert t["delivery"]["md_blob"] == r2["delivery"]["md_blob"]
    rev_rows = [r for r in d["events"] if r["type"] == "review"]
    assert rev_rows[-1]["blobs"]["delivery_md_blob"] == r2["delivery"]["md_blob"]


# ── 6. 進行中工具 step_start 與即時監控 ─────────────────────────────────

def test_step_start_threshold_and_signed_live_watch(env: pathlib.Path) -> None:
    p = _proj(env)
    rec = Recorder(p)
    a = Actor("claude", "S1")

    # Fast tool (< 3.0s): default delay_s=3.0 does NOT emit step_start
    rec.pre("fast-1", a, "Read", {"file_path": str(p / "a.txt")})
    rec.post("fast-1", a, "Read", {"file_path": str(p / "a.txt")}, "hi")
    assert not any(e.get("type") == "step_start" for e in rec.events())

    # Slow tool (> 3.0s): emit_overdue_step_starts emits signed step_start
    pend = rec.pre("slow-1", a, "Bash", {"command": "pytest -q"})
    emitted = rec.emit_overdue_step_starts(now=float(pend["t0"]) + 3.5)
    assert len(emitted) == 1
    assert emitted[0]["step"] == "slow-1" and emitted[0]["tool"] == "Bash"

    # Delete state.json to prove signed_live works WITHOUT unsigned state.json!
    rec.state_path.unlink()

    tail = watch.ProjectTail(rec.dir, objects_root=rec.blobs.root)
    try:
        tail.load()
        snap = tail.snapshot()
        assert snap["verify"]["ok"]
        assert len(snap["signed_live"]["running_tools"]) == 1
        assert snap["signed_live"]["running_tools"][0]["step"] == "slow-1"

        # Now tool finishes -> watch incrementally clears running_tools
        rec.post("slow-1", a, "Bash", {"command": "pytest -q"}, "passed")
        tail.poll()
        snap2 = tail.snapshot()
        assert snap2["verify"]["ok"]
        assert snap2["signed_live"]["running_tools"] == []
    finally:
        tail.close()

    # Unconditional mode (delay_s=0.0) writes step_start immediately in pre()
    rec.step_start_delay_s = 0.0
    rec.pre("imm-1", a, "Read", {"file_path": str(p / "b.txt")})
    starts = [e for e in rec.events() if e.get("type") == "step_start" and e.get("step") == "imm-1"]
    assert len(starts) == 1


# ── Retention、Audit Export、舊鏈相容 ───────────────────────────────────

def test_retention_protects_phase3_blobs_and_audit_export_handles_new_types(
    env: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(zerostop, "_run_child", zerostop.check)
    p = _proj(env)
    (p / "out.txt").write_text("ok\n", encoding="utf-8")
    rec = Recorder(p)
    rec.step_start_delay_s = 0.0
    a = Actor("claude", "S1")
    sub = Actor("claude", "S1", agent="a1", agent_type="Explore")

    rec.prompt("write out.txt", session="S1")
    rec.subagent(sub, phase="start", task="subtask body")
    rec.pre("s1", a, "Write", {"file_path": str(p / "out.txt")})
    (p / "out.txt").write_text("ok2\n", encoding="utf-8")
    rec.post("s1", a, "Write", {"file_path": str(p / "out.txt")}, "written")
    rec.subagent(sub, phase="stop", reason="done", report="subtask report")
    zerostop.stop("claude", "S1", str(p), "Done.", mode="evidence")

    refs = retention.collect_project_blob_refs(rec.dir, rec.blobs)
    expected = refs["expected_store_refs"]

    evs = rec.events()
    sub_start = next(e for e in evs if e.get("type") == "subagent" and e.get("phase") == "start")
    sub_stop = next(e for e in evs if e.get("type") == "subagent" and e.get("phase") == "stop")
    st_start = next(e for e in evs if e.get("type") == "step_start")
    rev = next(e for e in evs if e.get("type") == "review")

    assert sub_start["task_blob"] in expected
    assert sub_stop["report_blob"] in expected
    assert st_start["input_blob"] in expected
    assert rev["delivery"]["md_blob"] in expected
    assert rev["delivery"]["json_blob"] in expected

    # Verify objects integrity check passes
    vobj = rec.verify_objects(verify_hashes=True)
    assert vobj["ok"], vobj

    # Audit export succeeds and recognizes all events
    records = audit_export.collect_all(vacant_home=env / "vh")
    assert any(r.get("project") == rec.dir.name or rec.dir.name in str(r) for r in records), records
    jsonl = audit_export.export_jsonl(records)
    assert jsonl.strip()


def test_legacy_review_without_checks_or_delivery_still_decodes(env: pathlib.Path) -> None:
    p = _proj(env)
    rec = Recorder(p)
    a = Actor("claude", "S1")
    rec.prompt("legacy request", session="S1")
    rec.pre("s1", a, "Read", {"file_path": str(p / "x.txt")})
    rec.post("s1", a, "Read", {"file_path": str(p / "x.txt")}, "hello")
    rec.append("review", {
        "session": "claude:S1", "action": "allow", "mode": "evidence",
        "findings": [], "resolved": [], "left_open": [],
    })
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert d["verify"]["ok"]
    t = d["turns"][0]
    assert t["check_summary"]["checks_total"] is None
    assert t["check_summary"]["checks_passed"] is None
    assert "delivery" not in t
