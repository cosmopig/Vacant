"""病歷解碼器（`vacant_network/trace/decode.py`＋`htmlexport.py`）：每一列查得回原行、竄改標出位置、只讀。

驗收條件（2026-11-30 第一期）：
- 每筆原始事件都對應一列或被計入收起數（筆數對得上）
- 每列 `src` 的雜湊＝原始行重算值
- 竄改 fixture 副本的一行 ⇒ 輸出標出驗證失敗的位置
- 全程 `$VACANT_HOME` 逐位元不變（同 `tests/test_statusboard.py` 的測法）
- HTML 不含外部 URL
"""
import gzip
import hashlib
import json
import pathlib
import re
import shutil

import pytest

from vacant_network import cli as top_cli
from vacant_network.adapters import hook
from vacant_network.adapters import install as INS
from vacant_network.intake import keys
from vacant_network.trace import decode as D
from vacant_network.trace import htmlexport as H
from vacant_network.trace import zerostop
from vacant_network.trace.recorder import Actor, Recorder

REPO = pathlib.Path(__file__).resolve().parent.parent
PI_FIX = REPO / "tests" / "data" / "zeroconfig_s40c0_curl"
CONTAINER = REPO / "ops" / "eval" / "evidence_20261008_091_container"
CONTAINER_CHAINS = sorted(CONTAINER.rglob("chain.ndjson"))
SALES = "date,region,amount\n2026-07-01,north,1200\n2026-07-02,south,845\n" \
        "2026-07-03,north,310\n2026-07-04,east,1990\n2026-07-05,south,467\n"
ASK = "Using data/sales.csv, write the total amount to report.md."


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


def _tree(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir")
            for p in sorted(root.rglob("*"))}


def _raw_lines(pdir):
    out = []
    for p in D.volume_paths(pdir):
        data = D.read_volume(p)
        for i, x in enumerate(data.split(b"\n")[:-1] if data.endswith(b"\n") else data.split(b"\n")[:-1]):
            if x.strip():
                out.append((p.name, i + 1, x))
    return out


def _assert_rows_match_source(pdir, d):
    raw = _raw_lines(pdir)
    c = d["counts"]
    assert c["raw"] == len(raw) == len(d["events"])
    assert c["rows"] + c["collapsed"] == c["raw"]
    assert c["collapsed"] == sum(1 for r in d["events"] if r["collapsed"])
    by_loc = {(f, n): x for f, n, x in raw}
    for r in d["events"]:
        s = r["src"]
        assert s["sha256"] == hashlib.sha256(by_loc[(s["file"], s["line"])]).hexdigest()
        if s["seq"] is not None:
            assert json.loads(by_loc[(s["file"], s["line"])])["seq"] == s["seq"] == r["seq"]


# ── fixture：每筆對得上、雜湊對得上 ─────────────────────────────────────────
def test_pi_fixture_every_event_has_a_row_and_its_source_hash():
    d = D.decode_project(PI_FIX, objects_root=PI_FIX / "objects")
    _assert_rows_match_source(PI_FIX, d)
    assert d["verify"]["ok"] and d["verify"]["entries_verified"] == 12
    [t] = d["turns"]
    assert t["request"].startswith("Fill in report.md") and len(t["request"]) <= D.PROMPT_PREVIEW
    assert t["request_source"] == "prompt" and t["steps"] == 9
    assert "report.md" in t["edits"] and any(c["cmd"] == "ls -F" for c in t["commands"])
    assert t["check_summary"]["reviews"] == 0 and t["check_summary"]["text"] == "這個回合沒有驗收紀錄"
    # pi 的模型 id 是 agent 自己說的
    step = next(r for r in d["events"] if r["type"] == "step")
    assert step["who"]["model_label"] == D.SELF_REPORTED
    assert d["workspace"].startswith("~/")       # 家目錄不外露


@pytest.mark.skipif(not CONTAINER_CHAINS, reason="container evidence fixture not present")
@pytest.mark.parametrize("chain", CONTAINER_CHAINS, ids=lambda p: str(p.relative_to(CONTAINER).parent))
def test_container_chains_every_event_has_a_row_and_its_source_hash(chain):
    d = D.decode_project(chain.parent)
    _assert_rows_match_source(chain.parent, d)
    assert d["verify"]["ok"], d["verify"]
    # 每一個驗收（review）都落在某個回合的卡片上
    in_turn = {i for t in d["turns"] for i in t["rows"]}
    for r in d["events"]:
        if r["type"] in ("review", "step"):
            assert r["idx"] in in_turn


def test_container_fixture_has_sent_back_turns():
    if not CONTAINER_CHAINS:
        pytest.skip("container evidence fixture not present")
    texts = [t["check_summary"]["text"] for c in CONTAINER_CHAINS
             for t in D.decode_project(c.parent)["turns"]]
    assert any(x.startswith("退回 1 次後放行") for x in texts)


# ── 竄改：標出位置 ─────────────────────────────────────────────────────────
def _copy_fixture(tmp_path):
    dst = tmp_path / "proj"
    dst.mkdir()
    shutil.copy2(PI_FIX / "chain.ndjson", dst / "chain.ndjson")
    return dst


def test_tampered_line_is_located_by_file_line_and_seq(tmp_path):
    dst = _copy_fixture(tmp_path)
    lines = (dst / "chain.ndjson").read_bytes().split(b"\n")
    e = json.loads(lines[5])
    e["payload"]["wall_ms"] = 1                  # 改一個數字、JSON 仍合法
    lines[5] = json.dumps(e, separators=(",", ":"), sort_keys=True).encode()
    (dst / "chain.ndjson").write_bytes(b"\n".join(lines))
    d = D.decode_project(dst)
    v = d["verify"]
    assert v["ok"] is False
    assert v["first_bad"]["file"] == "chain.ndjson" and v["first_bad"]["line"] == 6
    assert v["first_bad"]["seq"] == 6 and "signature" in v["first_bad"]["reason"]
    assert "chain.ndjson 第 6 行（seq 6）" in v["summary"]
    by_seq = {r["seq"]: r for r in d["events"]}
    assert by_seq[5]["verify"] == "ok" and by_seq[6]["verify"] == "bad"
    assert all(by_seq[s]["verify"] == "after_break" for s in range(7, 13))
    _assert_rows_match_source(dst, d)            # 竄改後的行照樣有一列、雜湊是新行的


def test_deleted_line_is_located_as_a_gap(tmp_path):
    dst = _copy_fixture(tmp_path)
    lines = (dst / "chain.ndjson").read_bytes().split(b"\n")
    del lines[3]
    (dst / "chain.ndjson").write_bytes(b"\n".join(lines))
    v = D.decode_project(dst)["verify"]
    assert v["ok"] is False and v["first_bad"]["line"] == 4 and v["first_bad"]["seq"] == 5
    assert "seq gap" in v["first_bad"]["reason"]


def test_partial_tail_line_is_not_a_row(tmp_path):
    dst = _copy_fixture(tmp_path)
    with (dst / "chain.ndjson").open("ab") as f:
        f.write(b'{"seq": 13, "type": "st')
    d = D.decode_project(dst)
    assert d["counts"]["raw"] == 12 and d["counts"]["torn_bytes"] > 0 and d["verify"]["ok"]


# ── 封印卷 ─────────────────────────────────────────────────────────────────
def _fill(rec, ws, n):
    main = Actor("pi", "s1")
    rec.prompt("please write the files", session="s1")
    for i in range(n):
        payload = {"file_path": f"f{i}.txt"}
        rec.pre(f"t{i}", main, "Write", payload)
        (ws / f"f{i % 7}.txt").write_text(f"content {i}\n")
        rec.post(f"t{i}", main, "Write", payload, "ok")


def test_sealed_volumes_are_read_in_order_and_verified(env):
    keys.init_local()
    ws = env / "ws"
    ws.mkdir()
    rec = Recorder(ws)
    rec.volume_max_entries = 5
    _fill(rec, ws, 14)
    d = D.decode_project(rec.dir)
    assert d["counts"]["volumes"] > 2
    _assert_rows_match_source(rec.dir, d)
    assert d["verify"]["ok"], d["verify"]
    assert d["counts"]["raw"] == len(rec.events())
    assert sum(1 for r in d["events"] if r["type"] == "volume_seal") == d["counts"]["volumes"] - 1
    [t] = d["turns"]
    assert t["steps"] == 14 and t["request"] == "please write the files"
    # 封印卷被改 ⇒ 指出是哪一個卷
    vol = sorted(p for p in rec.dir.iterdir() if p.name.startswith("chain-"))[0]
    if vol.name.endswith(".gz"):                 # 封印時自動壓縮：解開、改一個字、再壓回去
        raw = gzip.decompress(vol.read_bytes())
        vol.write_bytes(gzip.compress(raw.replace(b'"f1.txt"', b'"fX.txt"', 1)))
    else:
        vol.write_bytes(vol.read_bytes().replace(b'"f1.txt"', b'"fX.txt"', 1))
    v = D.decode_project(rec.dir)["verify"]
    assert v["ok"] is False and v["first_bad"]["file"] == vol.name


# ── 子 agent：拿得到才連、拿不到掛來源不明 ───────────────────────────────
def test_child_agents_tree_uses_only_recorded_links(env):
    keys.init_local()
    ws = env / "ws"
    ws.mkdir()
    rec = Recorder(ws)
    main = Actor("claude", "S")
    rec.prompt("do the thing", session="S")
    rec.pre("t1", main, "Task", {"description": "explore", "prompt": "look around"})
    child = Actor("claude", "S", agent="a1", agent_type="Explore")
    rec.pre("c1", child, "Read", {"file_path": str(ws / "x")})
    rec.post("c1", child, "Read", {"file_path": str(ws / "x")}, "ok")
    rec.post("t1", main, "Task", {"description": "explore"}, "done")
    d = D.decode_project(rec.dir)
    [s] = d["agents"]
    assert s["main"]["steps"] == 1 and s["main"]["children"] == []
    assert [n["agent"] for n in s["unknown_parent"]] == ["a1"]      # 沒有 spawned_by ⇒ 不猜
    [t] = d["turns"]
    assert t["subagents"] == {"a1": {"agent_type": "Explore", "steps": 1}}
    task = next(r for r in d["events"] if r.get("step") == "t1")
    assert task["action"] == "subagent"


# ── 真的掛鉤流程：退回 → 改好 → 放行；全程只讀 ───────────────────────────
class Agent:
    def __init__(self, proj, session="S"):
        self.p, self.s, self.n = proj, session, 0

    def ask(self, text):
        hook.handle("claude", "UserPromptSubmit", {"session_id": self.s, "cwd": str(self.p), "prompt": text})

    def step(self, tool, inp, output=None, *, write=None):
        self.n += 1
        pre = {"session_id": self.s, "cwd": str(self.p), "tool_name": tool,
               "tool_use_id": f"t{self.n}", "tool_input": inp}
        hook.handle("claude", "PreToolUse", pre)
        for rel, content in (write or {}).items():
            (self.p / rel).write_text(content)
        hook.handle("claude", "PostToolUse", {**pre, "tool_response": output or {}})

    def stop(self, final="Done."):
        out, _e, _c = hook.handle("claude", "Stop", {
            "session_id": self.s, "cwd": str(self.p), "hook_event_name": "Stop",
            "stop_hook_active": False, "last_assistant_message": final})
        return json.loads(out) if out else {}


def _sent_back_then_fixed(env):
    p = INS.state_root() / "install.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"agents": {}, "mode": "evidence"}))
    proj = env / "work" / "proj"
    (proj / "data").mkdir(parents=True)
    (proj / "data" / "sales.csv").write_text(SALES)
    (proj / ".git").mkdir()
    a = Agent(proj)
    a.ask(ASK)
    a.step("Write", {"file_path": str(proj / "report.md"), "content": "x"}, {},
           write={"report.md": "# Sales\n\nTotal amount: 5,200\n"})
    assert a.stop().get("decision") == "block"
    a.step("Read", {"file_path": str(proj / "data" / "sales.csv")}, {"file": {"content": SALES}})
    a.step("Bash", {"command": "export OPENAI_API_KEY=sk-abcdefghijklmnop1234 && python3 -c 'print(1)'"},
           {"stdout": "1"})
    a.step("Write", {"file_path": str(proj / "report.md"), "content": "y"}, {},
           write={"report.md": "# Sales\n\nTotal amount: 4,812\n"})
    assert "decision" not in a.stop("The total is 4,812.")
    return proj


def test_sent_back_then_fixed_turn_card(env):
    proj = _sent_back_then_fixed(env)
    rec = Recorder(proj)
    d = D.decode_project(rec.dir, objects_root=rec.blobs.root)
    _assert_rows_match_source(rec.dir, d)
    assert d["verify"]["ok"]
    t = d["turns"][0]
    assert t["request"] == ASK
    assert t["sent_back"] == 1 and t["delivered"] == {"seq": t["delivered"]["seq"], "left_open": 0}
    assert t["check_summary"]["text"] == "退回 1 次後放行，交件時沒有沒過的項目"
    assert t["check_summary"]["found"] >= 1
    assert "data/sales.csv" in " ".join(t["reads"]) and any("report.md" in e for e in t["edits"])
    [cmd] = t["commands"]
    assert "sk-abcdefghijklmnop1234" not in cmd["cmd"] and "[已遮罩]" in cmd["cmd"]
    steps = [r for r in d["events"] if r["type"] == "step"]
    reviews = [r for r in d["events"] if r["type"] == "review"]
    assert [r["result"] for r in reviews] == ["fail", "ok"]
    assert steps[0]["check_seq"] == reviews[0]["seq"] and steps[-1]["check_seq"] == reviews[1]["seq"]
    # 遮罩只在呈現層：原始物件庫裡的原文沒變
    blob = steps[2]["blobs"]["input_blob"]
    assert b"sk-abcdefghijklmnop1234" in (rec.blobs.root / blob[:2] / blob).read_bytes()
    dump = json.dumps(d, ensure_ascii=False)
    assert "sk-abcdefghijklmnop1234" not in dump and str(env / "home") not in dump
    assert d["live"]["label"] == D.UNSIGNED


def test_cli_decoded_show_json_and_export_leave_vacant_home_byte_identical(env, monkeypatch, capsys):
    proj = _sent_back_then_fixed(env)
    monkeypatch.chdir(proj)
    before = _tree(env / "vh")
    assert top_cli.main(["trace", "show", "--decoded"]) in (0, 1)
    text = capsys.readouterr().out
    assert "回合 1" in text and "退回 1 次後放行" in text and "Same-user key limit" in text
    assert top_cli.main(["trace", "show", "--decoded", "--json"]) in (0, 1)
    j = json.loads(capsys.readouterr().out)
    assert j["schema"] == D.SCHEMA and j["counts"]["raw"] == len(j["events"])
    out = env / "out.html"
    assert top_cli.main(["trace", "export", "--html", str(out)]) in (0, 1)
    assert _tree(env / "vh") == before
    assert out.stat().st_size > 0


# ── HTML ──────────────────────────────────────────────────────────────────
_EXTERNAL = re.compile(r"(?i)(?:https?|ftp|wss?|file)://|\b(?:src|href)\s*=|@import|url\(|//cdn")


def test_html_is_self_contained_and_has_no_external_url():
    d = D.decode_project(PI_FIX, objects_root=PI_FIX / "objects")
    # 這條病歷的提示與指令裡真的有網址：輸出前要去活化
    assert "http://s40" in json.dumps(d)
    html = H.render_html(d)
    assert _EXTERNAL.search(html) is None, _EXTERNAL.search(html)
    assert "default-src 'none'" in html
    assert "Same-user key limit" in html and D.SAME_USER_KEY_LIMIT in html
    assert "http[:]//s40" in html
    # 資料區塊不會提早關掉 script
    body = html.split('id="vacant-data">', 1)[1].split("</script>", 1)[0]
    assert "<" not in body
    assert json.loads(body.replace("\\u003c", "<"))["counts"]["raw"] == 12


def test_mask_patterns():
    s = ("Authorization: Bearer abcdefghijklmnop\nghp_abcdefghijklmnopqrstuv AKIAABCDEFGHIJKLMNOP "
         "sk-proj-abcdefghijkl /home/alice/x /Users/bob/y\n-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n"
         "-----END OPENSSH PRIVATE KEY-----")
    m = D.mask(s)
    for bad in ("abcdefghijklmnop", "ghp_abcdef", "AKIAABCDEF", "sk-proj", "alice", "bob", "AAAA"):
        assert bad not in m
    assert "~/x" in m and "~/y" in m and "[已遮罩：私鑰]" in m


# ── 審查回歸（PR #117 Devin Review）────────────────────────────────────
def test_blob_reference_is_never_a_path(tmp_path):
    (tmp_path / "objects").mkdir()
    (tmp_path / "secret.txt").write_text("x")
    b = D.Blobs(tmp_path / "objects")
    assert b.get("../secret.txt") is None and b.get("..") is None and b.get("ab/../../secret.txt") is None


def test_quoted_and_flag_credentials_are_masked():
    m = D.mask('export DB_PASSWORD="hunter two" && mysql --password s3cr3tpw; TOKEN=\'abc def\'')
    for bad in ("hunter", "s3cr3tpw", "abc def"):
        assert bad not in m


def test_damaged_actor_and_unfinished_step_do_not_claim_success():
    assert D._who(["x"])["role"] == "main" and D._session_key(["x"]) is None
    assert D._step_row({"tool": "Bash", "post_missing": "session ended"}, D.Blobs(None))["result"] == "unknown"


def _r(i, typ, **kw):
    who = {"platform": "claude", "session": "S", "agent": None}
    base = {"idx": i, "seq": i + 1, "t_ms": i, "type": typ, "who": who, "collapsed": False, "flags": [],
            "action": "other", "object": [], "result": "none", "reads": [], "writes": []}
    base.update(kw)
    return base


def test_review_links_only_steps_of_its_own_request_and_turn_counts_only_observed_files():
    rows = [_r(0, "prompt", action="request", prompt_preview="a"),
            _r(1, "step", action="read", object=["missing.txt"], result="fail"),
            _r(2, "step", action="edit", object=["denied.txt"], result="blocked"),
            _r(3, "step", action="read", object=["*.py"], result="ok", object_is_pattern=True),
            _r(4, "prompt", action="request", prompt_preview="b"),
            _r(5, "step", action="read", object=["ok.txt"], result="ok"),
            _r(6, "review", action="check", result="ok",
               check={"review_action": "allow", "round": 1, "findings": [], "resolved": [], "left_open": []})]
    D.link_checks(rows)
    assert rows[1]["check_seq"] is None and rows[2]["check_seq"] is None and rows[5]["check_seq"] == 7
    t1, t2 = D.build_turns(rows)
    assert t1["reads"] == [] and t1["edits"] == [] and t2["reads"] == ["ok.txt"]


def test_unverified_ledger_anchor_is_not_used(tmp_path):
    proj = PI_FIX
    fake = tmp_path / "t.ndjson"
    fake.write_text(json.dumps({"stream_id": "0" * 64, "branch_id": "main", "seq": 1, "prev_hash": "0" * 64,
                                "ts_ms": 1, "type": "trace_head", "sig": "00",
                                "payload": {"project": proj.name, "seq": 1, "hash": "0" * 64}}) + "\n")
    d = D.decode_project(proj, objects_root=proj / "objects", ledger_paths=[fake])
    assert "ledger_anchor" not in d["verify"] and d["ledger_anchors"][0]["ledger_verified"] is False
    assert any("its trace anchor is not used" in n for n in d["verify"]["notes"])


def test_bad_ledger_signature_and_do_retry_mapping(tmp_path):
    assert D._ledger_verified(json.dumps({"stream_id": "0" * 64, "branch_id": "main", "seq": 1,
                                          "prev_hash": "0" * 64, "ts_ms": 1, "type": "ledger_genesis",
                                          "sig": "zz", "payload": {"signer": "00" * 32}}).encode() + b"\n",
                              None)[0] is False

    class L:
        def __init__(self, seq, typ, payload):
            self.entry = type("E", (), {"seq": seq, "type": typ, "payload": payload, "ts_ms": seq,
                                        "hash": lambda self: "h"})()
            self.file, self.line, self.sha256, self.error = "chain.ndjson", seq, "s", None

    lines = [L(1, "prompt", {"session": "do:r1", "source": "user"}),
             L(2, "session_seen", {"actor": {"platform": "claude", "session": "A"}, "do_run": "r1"}),
             L(3, "prompt", {"session": "do:r1", "source": "user"}),
             L(4, "session_seen", {"actor": {"platform": "claude", "session": "B"}, "do_run": "r1"})]
    rows = D.decode_lines(lines, D.Blobs(None))
    assert rows[0]["who"]["session"] == "A" and rows[2]["who"]["session"] == "B"
    # 壞掉的 seq（字串）不讓解碼中止
    lines.append(L("5", "session_seen", {"actor": {"platform": "claude", "session": "C"}, "do_run": "r1"}))
    lines.append(L("x", "prompt", {"session": "do:r1", "source": "user"}))
    assert len(D.decode_lines(lines, D.Blobs(None))) == 6


def test_json_secrets_ledger_broken_and_observe_mode_allow(tmp_path):
    m = D.mask('{"password": "hunter2", "api_key":"abc", "tokens": 5}')
    assert "hunter2" not in m and "abc" not in m and '"tokens": 5' in m
    r = D._review_row({"action": "allow", "mode": "observe", "left_open": [],
                       "findings": [{"finding_id": "z1", "kind": "unread", "path": "a.csv"}]})
    assert r["result"] == "fail" and r["check"]["left_open"] == ["z1"]
    assert D._review_row({"action": "allow", "left_open": [], "findings": []})["result"] == "ok"
    # trace_broken：帳本得自己驗得過——用真的 Ledger 寫
    from vacant_network.intake.ledger import Ledger
    led = Ledger("t-broken", root=tmp_path / "vh")
    led.append("trace_broken", {"project": PI_FIX.name, "seq": 3, "why": "signature"})
    d = D.decode_project(PI_FIX, objects_root=PI_FIX / "objects", ledger_paths=[led.path])
    assert d["verify"]["ok"] is False and d["verify"]["ledger_broken"]["seq"] == 3
