"""OTLP/JSON 匯出（`vacant_network/trace/otelexport.py`，`vacant trace export --otel`）。

驗收條件（2026-11-30）：
- 結構符合 OTLP/JSON：必要欄位、traceId 32 hex／spanId 16 hex、父子關係、時間戳單調
- span 數＋span event 數＝解碼列數（收起的維護列另計）
- 預設輸出不含內容字串（提示、指令、工具輸出、路徑）；`--include-content` 才有遮罩後內容
- 只讀：`$VACANT_HOME` 逐位元不變
"""
import json
import re

import pytest

from vacant_network import cli as top_cli
from vacant_network.intake import keys
from vacant_network.trace import decode as D
from vacant_network.trace import otelexport as OT
from vacant_network.trace import zerostop
from vacant_network.trace.recorder import Actor, Recorder

from test_trace_decode import ASK, CONTAINER_CHAINS, PI_FIX, _sent_back_then_fixed, _tree


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    monkeypatch.setenv("VACANT_HOOK_NO_GC", "1")
    for k in ("VACANT_TRACE", "VACANT_MODE", "VACANT_HOOK_NO_STOP", "VACANT_FEEDBACK_MODE",
              "CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CONFIG_HOME", "PI_CODING_AGENT_DIR"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(zerostop, "_run_child", zerostop.check)
    return tmp_path

_HEX32 = re.compile(r"[0-9a-f]{32}")
_HEX16 = re.compile(r"[0-9a-f]{16}")


def _spans(doc):
    [rs] = doc["resourceSpans"]
    [ss] = rs["scopeSpans"]
    return ss["spans"]


def _attr(obj, key):
    for a in obj.get("attributes") or []:
        if a["key"] == key:
            v = a["value"]
            [(k, x)] = v.items()
            return int(x) if k == "intValue" else x
    return None


def _assert_otlp(doc, d):
    spans = _spans(doc)
    [rs] = doc["resourceSpans"]
    assert _attr(rs["resource"], "service.name") == "vacant"
    assert _attr(rs["resource"], "vacant.chain.ok") == d["verify"]["ok"]
    assert doc["vacant"]["chain"]["ok"] == d["verify"]["ok"]
    by_id = {}
    for s in spans:
        for k in ("traceId", "spanId", "name", "kind", "startTimeUnixNano", "endTimeUnixNano", "attributes"):
            assert k in s, k
        assert _HEX32.fullmatch(s["traceId"]) and s["traceId"].strip("0")
        assert _HEX16.fullmatch(s["spanId"]) and s["spanId"].strip("0")
        assert s["kind"] == 1
        assert s["spanId"] not in by_id
        by_id[s["spanId"]] = s
        st, en = int(s["startTimeUnixNano"]), int(s["endTimeUnixNano"])
        assert 0 < st <= en
        ev_t = [int(e["timeUnixNano"]) for e in s.get("events", [])]
        assert ev_t == sorted(ev_t) and all(st <= t <= en for t in ev_t)
        assert _attr(s, "vacant.src.seq") is not None and len(_attr(s, "vacant.src.sha256")) == 64
        for e in s.get("events", []):
            assert len(_attr(e, "vacant.src.sha256")) == 64
    roots = [s for s in spans if "parentSpanId" not in s]
    assert len({s["traceId"] for s in roots}) == len(roots) == len({s["traceId"] for s in spans})
    for s in spans:
        if "parentSpanId" in s:
            p = by_id[s["parentSpanId"]]
            assert p["traceId"] == s["traceId"]
            assert int(p["startTimeUnixNano"]) <= int(s["startTimeUnixNano"])
            assert int(s["endTimeUnixNano"]) <= int(p["endTimeUnixNano"])
    # 每一列（不含收起的）恰好變成一個 span 或一個 span event；src 雜湊對得上解碼列
    c = doc["vacant"]["counts"]
    n_events = sum(len(s.get("events", [])) for s in spans)
    row_spans = [s for s in spans if _attr(s, "vacant.span.kind") == "step"]
    assert c["rows_as_spans"] == len(row_spans) and c["rows_as_span_events"] == n_events
    assert c["rows_as_spans"] + c["rows_as_span_events"] == d["counts"]["rows"]
    assert c["spans"] == len(spans) == len(row_spans) + sum(c["structural_spans"].values())
    assert c["collapsed_not_exported"] == d["counts"]["collapsed"]
    exported = sorted([_attr(s, "vacant.src.sha256") for s in row_spans]
                      + [_attr(e, "vacant.src.sha256") for s in spans for e in s.get("events", [])])
    assert exported == sorted(r["src"]["sha256"] for r in d["events"] if not r.get("collapsed"))
    assert c["structural_spans"]["turn"] + c["turns_only_collapsed_not_exported"] == len(d["turns"])
    return spans


def test_pi_fixture_exports_valid_otlp():
    d = D.decode_project(PI_FIX, objects_root=PI_FIX / "objects")
    doc = OT.build_otlp(d, blobs=D.Blobs(PI_FIX / "objects"), project_dir=PI_FIX)
    spans = _assert_otlp(doc, d)
    tools = [s for s in spans if _attr(s, "gen_ai.operation.name") == "execute_tool"]
    assert tools and all(s["name"] == f"execute_tool {_attr(s, 'gen_ai.tool.name')}" for s in tools)
    assert all(_attr(s, "vacant.input.bytes") > 0 for s in tools)
    [turn] = [s for s in spans if _attr(s, "vacant.span.kind") == "turn"]
    assert turn["name"] == "invoke_agent" and _attr(turn, "gen_ai.operation.name") == "invoke_agent"
    assert _attr(turn, "gen_ai.conversation.id") == d["turns"][0]["who"]["session"]
    assert OT.dumps(doc) == OT.dumps(OT.build_otlp(d, blobs=D.Blobs(PI_FIX / "objects"), project_dir=PI_FIX))


@pytest.mark.parametrize("chain", CONTAINER_CHAINS[:12], ids=lambda p: "/".join(p.parts[-4:-1]))
def test_container_chains_export_valid_otlp(chain):
    d = D.decode_project(chain.parent)
    _assert_otlp(OT.build_otlp(d, project_dir=chain.parent), d)


def test_sent_back_then_fixed_events_and_content_policy(env, monkeypatch, capsys):
    proj = _sent_back_then_fixed(env)
    rec = Recorder(proj)
    monkeypatch.chdir(proj)
    before = _tree(env / "vh")
    out, full = env / "o.json", env / "full.json"
    assert top_cli.main(["trace", "export", "--otel", str(out)]) in (0, 1)
    assert top_cli.main(["trace", "export", "--otel", str(full), "--include-content"]) in (0, 1)
    assert _tree(env / "vh") == before                       # 只讀
    assert "OTLP/JSON" in capsys.readouterr().out
    text = out.read_text()
    assert text.count("\n") == 1                             # 一行一份請求（collector 的 otlpjsonfile 吃這個）
    doc = json.loads(text)
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    spans = _assert_otlp(doc, d)
    [turn] = [s for s in spans if _attr(s, "vacant.span.kind") == "turn"]
    names = [e["name"] for e in turn["events"]]
    assert names[0] == "vacant.request"
    assert names.count("vacant.check.sent_back") == 1 and names[-1] == "vacant.check.delivered"
    sb = next(e for e in turn["events"] if e["name"] == "vacant.check.sent_back")
    assert _attr(sb, "vacant.check.findings.count") >= 1 and _attr(sb, "vacant.check.round") == 1
    assert _attr(turn, "vacant.check.sent_back.count") == 1
    assert _attr(turn, "vacant.check.delivered.left_open.count") == 0
    # 預設：不含提示、指令、工具輸出、路徑、家目錄；只有雜湊與長度
    req = turn["events"][0]
    assert _attr(req, "vacant.prompt.bytes") == len(ASK.encode())
    for s in ("sales.csv", "report.md", "Total amount", "python3 -c", "OPENAI_API_KEY", ASK[:20],
              "sk-abcdefghijklmnop1234", str(env / "home"), str(proj)):
        assert s not in text, s
    # --include-content：遮罩後內容在，金鑰與家目錄仍不在
    ftext = full.read_text()
    assert ASK in ftext and "report.md" in ftext and "python3 -c" in ftext
    assert "sk-abcdefghijklmnop1234" not in ftext and str(env / "home") not in ftext
    fdoc = json.loads(ftext)
    assert fdoc["vacant"]["content_included"] is True and doc["vacant"]["content_included"] is False
    assert len(_spans(fdoc)) == len(spans)


def test_subagent_parent_uses_recorded_link_or_is_marked(env):
    keys.init_local()
    ws = env / "ws"
    ws.mkdir()
    rec = Recorder(ws)
    main = Actor("claude", "S")
    rec.prompt("do the thing", session="S")
    rec.pre("t1", main, "Task", {"description": "explore", "prompt": "look around"})
    rec.prompt("look around", session="S", source="parent_agent", agent="a1", spawned_by="t1")
    a1 = Actor("claude", "S", agent="a1", agent_type="Explore")
    rec.pre("c1", a1, "Read", {"file_path": str(ws / "x")})
    rec.post("c1", a1, "Read", {"file_path": str(ws / "x")}, "ok")
    a2 = Actor("claude", "S", agent="a2", agent_type="Plan")      # 鏈上沒有 spawned_by
    rec.pre("c2", a2, "Read", {"file_path": str(ws / "y")})
    rec.post("c2", a2, "Read", {"file_path": str(ws / "y")}, "ok")
    rec.post("t1", main, "Task", {"description": "explore"}, "done")
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    doc = OT.build_otlp(d, blobs=D.Blobs(rec.blobs.root), project_dir=rec.dir)
    spans = _assert_otlp(doc, d)
    by = {s["spanId"]: s for s in spans}
    sub = {_attr(s, "vacant.agent.id"): s for s in spans if _attr(s, "vacant.span.kind") == "subagent"}
    assert sub["a1"]["name"] == "invoke_agent Explore" and _attr(sub["a1"], "gen_ai.agent.name") == "Explore"
    assert _attr(sub["a1"], "vacant.parent.resolved") is True
    caller = by[sub["a1"]["parentSpanId"]]
    assert caller["name"] == "execute_tool Task" and _attr(caller, "gen_ai.tool.call.id") == "t1"
    assert _attr(sub["a2"], "vacant.parent.resolved") is False
    assert _attr(sub["a2"], "vacant.parent.via") == "turn_fallback"
    assert _attr(by[sub["a2"]["parentSpanId"]], "vacant.span.kind") == "turn"
    child_steps = [s for s in spans if s.get("parentSpanId") == sub["a1"]["spanId"]]
    assert [s["name"] for s in child_steps] == ["execute_tool Read"]
    assert doc["vacant"]["counts"]["subagent_parent_unresolved"] == 1


def test_broken_chain_conclusion_is_at_top_level(tmp_path):
    import shutil
    dst = tmp_path / "proj"
    dst.mkdir()
    lines = (PI_FIX / "chain.ndjson").read_bytes().splitlines(keepends=True)
    lines[4] = lines[4].replace(b'"wall_ms":', b'"wall_ms":1', 1)
    (dst / "chain.ndjson").write_bytes(b"".join(lines))
    shutil.copytree(PI_FIX / "objects", dst / "objects")
    d = D.decode_project(dst, objects_root=dst / "objects")
    doc = OT.build_otlp(d, project_dir=dst)
    assert doc["vacant"]["chain"]["ok"] is False and doc["vacant"]["chain"]["first_bad"]["seq"] == 5
    [rs] = doc["resourceSpans"]
    assert _attr(rs["resource"], "vacant.chain.first_bad.seq") == 5
    assert "簽章" in doc["vacant"]["signatures"]
    assert any(_attr(s, "vacant.src.verify") == "bad" for s in _spans(doc))


def test_export_needs_a_target(env, monkeypatch):
    monkeypatch.chdir(env)
    with pytest.raises(SystemExit):
        top_cli.main(["trace", "export"])


def test_usage_only_turn_after_delivery_is_not_an_invocation(env, monkeypatch):
    from vacant_network.trace import capture
    proj = _sent_back_then_fixed(env)
    rec = Recorder(proj)
    sess = D.decode_project(rec.dir, objects_root=rec.blobs.root)["turns"][0]["who"]["session"]
    capture.record_model_usage(rec, Actor("claude", sess), "claude", {}, scope="session",
                               transcript_truncated=True)
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    assert len(d["turns"]) == 2                              # 解碼器為收尾的 model_usage 開了一個回合
    doc = OT.build_otlp(d, blobs=D.Blobs(rec.blobs.root), project_dir=rec.dir)
    spans = _assert_otlp(doc, d)
    assert len([s for s in spans if _attr(s, "vacant.span.kind") == "turn"]) == 1
    assert doc["vacant"]["counts"]["turns_only_collapsed_not_exported"] == 1


def test_project_dir_alone_uses_the_default_object_store(tmp_path, capsys):
    import shutil
    proj = tmp_path / "vh" / "projects" / "p1"
    shutil.copytree(PI_FIX, proj, ignore=shutil.ignore_patterns("objects"))
    shutil.copytree(PI_FIX / "objects", tmp_path / "vh" / "objects")
    out = tmp_path / "o.json"
    assert top_cli.main(["trace", "export", "--project-dir", str(proj), "--otel", str(out)]) == 0
    tools = [s for s in _spans(json.loads(out.read_text()))
             if _attr(s, "gen_ai.operation.name") == "execute_tool"]
    assert tools and all(_attr(s, "vacant.input.bytes") > 0 for s in tools)


def test_export_refuses_to_overwrite_the_trace(tmp_path):
    import shutil
    proj = tmp_path / "proj"
    shutil.copytree(PI_FIX, proj)
    before = _tree(proj)
    for argv in (["--otel", str(proj / "chain.ndjson")], ["--html", str(proj / "objects" / "x")],
                 ["--html", str(tmp_path / "same"), "--otel", str(tmp_path / "same")]):
        with pytest.raises(SystemExit):
            top_cli.main(["trace", "export", "--project-dir", str(proj), *argv])
    assert _tree(proj) == before
    assert not (tmp_path / "same").exists()
