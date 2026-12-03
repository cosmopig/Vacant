"""`vacant watch`（`vacant_network/watch.py`）：即時、只讀、只在本機。

驗收條件（2026-11-30 第二期）：
- 假 agent 逐筆寫鏈時，每一筆 1 秒內出現在 SSE
- 封卷換檔不漏不重（和事後整條讀出來的 seq、src 一致）
- 半行不顯示（補完那一行才出現，且驗得過）
- 非本機 Host 回 403
- 全程 `$VACANT_HOME` 逐位元不變（同 `tests/test_statusboard.py` 的測法）
- 一萬筆首次載入時間在測試內量（目標 ≤2 秒；不達標照實報，不放寬）
"""
import hashlib
import http.client
import json
import os
import pathlib
import queue
import threading
import time

import pytest

from vacant_network import watch as W
from vacant_network.intake import keys
from vacant_network.trace import decode as D
from vacant_network.trace.recorder import Recorder

LOAD_TARGET_S = 2.0
RESULTS = pathlib.Path(os.environ.get("VACANT_WATCH_TIMING_OUT", "")) if os.environ.get(
    "VACANT_WATCH_TIMING_OUT") else None


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VACANT_HOME", str(tmp_path / "vh"))
    monkeypatch.setenv("VACANT_HOOK_NO_GC", "1")
    for k in ("VACANT_TRACE", "VACANT_MODE", "VACANT_HOOK_NO_STOP", "VACANT_FEEDBACK_MODE"):
        monkeypatch.delenv(k, raising=False)
    keys.init_local()
    ws = tmp_path / "ws"
    ws.mkdir()
    return tmp_path, ws


def _tree(root):
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir")
            for p in sorted(root.rglob("*"))}


def _step(rec, i, session="S", agent=None):
    actor = {"platform": "claude", "session": session}
    if agent:
        actor.update(agent=agent, agent_type="Explore")
    return rec.append("step", {"step": f"s{i}", "n": i, "actor": actor, "tool": "Bash",
                               "input_blob": None, "output_blob": None, "writes": [], "error": None,
                               "wall_ms": 5, "observed_by": "vacant_scan"})


def _get(srv, path, host="127.0.0.1"):
    c = http.client.HTTPConnection("127.0.0.1", srv.httpd.server_address[1], timeout=5)
    c.request("GET", path, headers={"Host": host})
    r = c.getresponse()
    body = r.read()
    c.close()
    return r.status, body


class _SSE:
    """背景讀 /events：每個 `update` 事件（收到的時間、內容）丟進 queue。"""

    def __init__(self, srv, since):
        self.q: queue.Queue = queue.Queue()
        self.c = http.client.HTTPConnection("127.0.0.1", srv.httpd.server_address[1], timeout=30)
        self.c.request("GET", f"/events?since={since}", headers={"Host": "127.0.0.1"})
        self.r = self.c.getresponse()
        assert self.r.status == 200
        assert self.r.getheader("Content-Type").startswith("text/event-stream")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        ev = None
        try:
            for raw in self.r.fp:
                line = raw.decode("utf-8").rstrip("\n")
                if line.startswith("event: "):
                    ev = line[7:]
                elif line.startswith("data: ") and ev == "update":
                    self.q.put((time.monotonic(), json.loads(line[6:])))
        except Exception:  # noqa: BLE001
            pass

    def seqs_until(self, want, deadline):
        got = set()
        while want not in got:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            try:
                t, d = self.q.get(timeout=left)
            except queue.Empty:
                return None
            got |= {r["seq"] for r in d["rows"]}
            if want in got:
                return t, d
        return None

    def close(self):
        try:
            self.c.sock.shutdown(2)
        except Exception:  # noqa: BLE001
            pass
        self.c.close()


def _server(rec, **kw):
    srv = W.WatchServer(rec.dir, port=0, poll_s=0.1, **kw)
    srv.start()
    return srv


def test_each_new_entry_shows_up_in_sse_within_one_second(env):
    _tmp, ws = env
    rec = Recorder(ws)
    rec.prompt("please run the tests", session="S")
    _step(rec, 0)
    srv = _server(rec)
    try:
        sse = _SSE(srv, srv.tail.version)
        worst = 0.0
        for i in range(1, 16):
            t0 = time.monotonic()
            e = _step(rec, i, agent="a1" if i % 4 == 0 else None)
            hit = sse.seqs_until(e["seq"], t0 + 1.0)
            assert hit is not None, f"seq {e['seq']} not in SSE within 1 s"
            worst = max(worst, hit[0] - t0)
            d = hit[1]
            assert d["verify"]["ok"], d["verify"]
            [row] = [r for r in d["rows"] if r["seq"] == e["seq"]]
            assert row["src"]["file"] == "chain.ndjson" and row["verify"] == "ok"
            time.sleep(0.05)
        # 子 agent 出現在 agent 樹裡
        assert any(c["agent"] == "a1" for s in d["agents"] for c in s["main"]["children"] + s["unknown_parent"])
        print(f"worst SSE latency {worst:.3f}s")
        sse.close()
    finally:
        srv.stop()


def test_volume_rotation_loses_and_duplicates_nothing(env):
    _tmp, ws = env
    rec = Recorder(ws)
    rec.volume_max_entries = 7
    for i in range(5):
        _step(rec, i)
    tail = W.ProjectTail(rec.dir)
    tail.load()
    for i in range(5, 60):
        _step(rec, i)
        if i % 3 == 0:                      # 有時候每筆都看、有時候一次跨過好幾次封卷
            tail.poll()
        if i == 40:
            for _ in range(3):
                _step(rec, 1000 + _)
    tail.poll()
    tail.poll()
    assert len(D.volume_paths(rec.dir)) > 5
    lines, _info = D.read_chain(rec.dir)
    want = [ln.entry.seq for ln in lines]
    got = [r["seq"] for r in tail.rows]
    assert got == want and len(set(got)) == len(got)
    assert tail.verify["ok"], tail.verify
    # 增量解碼和事後一次解碼的結果一樣（who、動作、結果；回合）
    batch = D.decode_lines(lines, D.Blobs(None))
    pick = ("who", "action", "result", "object", "type")
    assert [{k: r[k] for k in pick} for r in tail.rows] == [{k: r[k] for k in pick} for r in batch]
    D.link_checks(batch)
    assert [t["rows"] for t in tail.turns] == [t["rows"] for t in D.build_turns(batch)]
    # src 指得回去：卷檔名（封印後的名字，壓縮與否）＋行號＋該行 sha256 都對得上
    by_seq = {ln.entry.seq: ln for ln in lines}
    for r in tail.rows:
        ln = by_seq[r["seq"]]
        assert r["src"]["file"] in (ln.file, ln.file.removesuffix(".gz"))
        assert (r["src"]["line"], r["src"]["sha256"]) == (ln.line, ln.sha256)
    tail.close()


def test_partial_line_is_not_shown_until_complete(env):
    _tmp, ws = env
    rec = Recorder(ws)
    _step(rec, 0)
    _step(rec, 1)
    chain = rec.dir / "chain.ndjson"
    data = chain.read_bytes()
    last = data[data.rstrip(b"\n").rfind(b"\n") + 1:]
    chain.write_bytes(data[: len(data) - len(last)])      # 模擬寫到一半：先拿掉最後一行
    tail = W.ProjectTail(rec.dir)
    tail.load()
    n = len(tail.rows)
    with chain.open("ab") as f:
        f.write(last[:40])
    tail.poll()
    assert len(tail.rows) == n and tail.counts["torn_bytes"] == 40
    with chain.open("ab") as f:
        f.write(last[40:])
    tail.poll()
    assert len(tail.rows) == n + 1 and tail.counts["torn_bytes"] == 0
    assert tail.rows[-1]["src"]["sha256"] == hashlib.sha256(last.rstrip(b"\n")).hexdigest()
    assert tail.verify["ok"], tail.verify
    tail.close()


def test_non_local_host_is_refused_and_writes_are_405(env):
    _tmp, ws = env
    rec = Recorder(ws)
    _step(rec, 0)
    srv = _server(rec)
    try:
        for path in ("/", "/api/snapshot", "/events", "/api/raw?id=0"):
            st, _ = _get(srv, path, host="evil.example")
            assert st == 403, path
            st, _ = _get(srv, path, host="127.0.0.1.evil.example:80")
            assert st == 403, path
        c = http.client.HTTPConnection("127.0.0.1", srv.httpd.server_address[1], timeout=5)
        c.request("POST", "/api/snapshot", body=b"{}", headers={"Host": "127.0.0.1"})
        assert c.getresponse().status == 405
        c.close()
        assert srv.httpd.server_address[0] == "127.0.0.1"
    finally:
        srv.stop()


def test_vacant_home_is_byte_identical_and_page_is_self_contained(env):
    tmp, ws = env
    rec = Recorder(ws)
    rec.prompt("export OPENAI_API_KEY=sk-abcdefghijklmnop1234 and run it", session="S")
    _step(rec, 0)
    before = _tree(tmp / "vh")
    srv = _server(rec, trust=keys.Trust.load())
    try:
        st, page = _get(srv, "/")
        assert st == 200
        html = page.decode("utf-8")
        assert "http://" not in html and "https://" not in html and "src=" not in html
        st, body = _get(srv, "/api/snapshot")
        snap = json.loads(body)
        assert st == 200 and snap["verify"]["ok"] and snap["live"]["label"] == D.UNSIGNED
        assert snap["same_user_key_limit"] == D.SAME_USER_KEY_LIMIT
        assert "sk-abcdefghijklmnop1234" not in body.decode("utf-8")
        st, body = _get(srv, "/api/raw?id=1")
        assert st == 200 and json.loads(body)["raw"]
        st, _ = _get(srv, "/api/blob?sha=../../trust/identity.key")
        assert st == 404
        sse = _SSE(srv, 0)
        assert sse.q.get(timeout=3)[1]["version"] >= 1
        sse.close()
        for _ in range(5):
            srv.tail.poll()
    finally:
        srv.stop()
    assert _tree(tmp / "vh") == before


def test_ten_thousand_entries_first_load(env):
    tmp, ws = env
    rec = Recorder(ws)
    for i in range(10000):
        if i % 50 == 0:
            rec.prompt(f"request {i}", session="S")
        _step(rec, i, agent="a1" if i % 5 == 4 else None)
    n = len(D.read_chain(rec.dir)[0])
    before = _tree(tmp / "vh")
    t0 = time.perf_counter()
    srv = W.WatchServer(rec.dir, port=0, trust=keys.Trust.load())
    srv.start()
    try:
        st, body = _get(srv, "/api/snapshot")
        total = time.perf_counter() - t0
        snap = json.loads(body)
        assert st == 200 and snap["counts"]["raw"] == n and snap["verify"]["ok"]
        report = {"entries": n, "tail_load_s": round(srv.tail.load_s, 3),
                  "load_plus_first_snapshot_s": round(total, 3), "snapshot_bytes": len(body),
                  "target_s": LOAD_TARGET_S}
        print("watch first load:", json.dumps(report))
        if RESULTS:
            RESULTS.write_text(json.dumps(report) + "\n")
    finally:
        srv.stop()
    assert _tree(tmp / "vh") == before
    assert total <= LOAD_TARGET_S, f"first load {total:.2f}s > {LOAD_TARGET_S}s"


def test_explicit_workspace_wins_over_parent_project_root(env):
    """巢狀工作區與它的 git 根都有病歷：明講 `--workspace` 的那一個先用，不被上層的蓋過。"""
    tmp, ws = env
    (ws / ".git").mkdir()
    sub = ws / "sub"
    sub.mkdir()
    _step(Recorder(ws), 1)
    _step(Recorder(sub), 1)
    assert W.find_project(sub, exact_first=True) == D.find_project_dir(sub)
    assert W.find_project(sub) == D.find_project_dir(ws)
