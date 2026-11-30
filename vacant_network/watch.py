"""`vacant watch` — 即時看 agent 正在做什麼（第二期；只讀、只綁 127.0.0.1、純標準函式庫）。

設計：`docs/research/RECORD_DECODER_DESIGN_20261130.md` B2（tail）、B6（畫面）；解碼與渲染共用
`trace/decode.py`／`trace/htmlexport.py`（靜態 HTML 與即時畫面是同一套）。
承重的地方：
- **只讀**：不寫 `$VACANT_HOME` 底下任何檔（`tests/test_watch.py` 逐位元比對）；Host 檢查沿用
  `statusboard._Handler`（擋 DNS rebinding），寫入方法一律 405。
- **tail**：活動卷 `chain.ndjson` 開著不關、記 inode＋offset，只吃到最後一個換行為止（半行留在緩衝，
  不顯示）。封卷時 Recorder 先把 `volume_seal` 寫進舊卷再 `os.replace` 改名——舊 fd 還指著舊 inode，
  先把它讀乾淨再換到新的 `chain.ndjson`，所以不漏；seq 小於等於已收到的一律略過，所以不重。
  萬一中間錯過整卷（啟動時剛好封卷），就照 seq 缺口回頭從封印卷補。
- **驗鏈**：啟動全驗一次（`ChainVerifier`，判準同 `Logbook.verify_chain`），之後每一行增量驗；
  新出現的封印卷再跑一次封印檢查。head.json 在讀鏈**之前**讀，寫入中的新鏈頭不會被誤判成截短。
- `state.json` 只在 mtime 變了才重讀；它是**未簽、即時狀態**，畫面上照標。
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import threading
import time
import zlib
from typing import Any
from urllib.parse import parse_qs, urlparse

from .statusboard import _Handler as _BoardHandler
from .trace import decode as D
from .trace.htmlexport import CSS, RENDER_JS, data_json

DEFAULT_PORT = 7791
POLL_S = 0.2
_SHA = re.compile(r"^[0-9a-f]{64}$")


class ProjectTail:
    """一個專案的病歷：啟動全讀全驗，之後 `poll()` 只吃新增的完整行。"""

    def __init__(self, project_dir: pathlib.Path, objects_root: pathlib.Path | None = None,
                 trust: Any = None) -> None:
        self.dir = pathlib.Path(project_dir)
        if objects_root is None:
            cand = self.dir.parent.parent / "objects"
            objects_root = cand if cand.is_dir() else None
        self.blobs = D.Blobs(objects_root)
        self.trust = trust
        self.lock = threading.Condition()
        self.version = 0
        self.lines: list[D.RawLine] = []
        self.rows: list[dict[str, Any]] = []
        self.verifier = D.ChainVerifier()
        self.decoder = D.RowDecoder(self.blobs)
        self.info: dict[str, Any] = {"volumes": [], "volume_errors": [], "torn_bytes": 0}
        self.sealed_seen: set[str] = set()
        self._plain_sealed: dict[str, list[tuple[D.RawLine, dict[str, Any]]]] = {}
        self.head: Any = None
        self._fd: Any = None
        self._ino: int | None = None
        self._torn = 0                       # 活動卷尾巴半行的位元組數（fd 停在半行開頭，下次重讀）
        self._line_no = 0
        self._pending_checks: dict[str, list[dict[str, Any]]] = {}
        self._state_mtime: int | None = None
        self.live: dict[str, Any] = D.live_state(self.dir)
        self.signed_live: dict[str, Any] = {"running_tools": [], "running_subagents": []}
        self.turns: list[dict[str, Any]] = []
        self._turn_json: dict[int, str] = {}
        self._turn_rev: dict[int, int] = {}
        self.verify: dict[str, Any] = {}
        self.counts: dict[str, Any] = {}
        self.agents: list[dict[str, Any]] = []
        self.load_s: float | None = None
        self.reset_version = 0
        self._objects_root = objects_root

    # ------------------------------------------------------------------ 讀
    def _open_active(self) -> bool:
        p = self.dir / "chain.ndjson"
        try:
            fd = open(p, "rb")  # noqa: SIM115 — 刻意開著不關（tail）
        except OSError:
            return False
        if self._fd is not None:
            self._fd.close()
        self._fd, self._ino = fd, os.fstat(fd.fileno()).st_ino
        self._torn, self._line_no = 0, 0
        return True

    def _drain(self) -> list[D.RawLine]:
        """把目前 fd 讀到檔尾；只回完整行。fd 停在半行的開頭（不留緩衝）：Recorder 修半行
        （`_repair_tail` 截掉再接新行）時，下次從同一個位置重讀到的就是新的那一行。"""
        if self._fd is None:
            return []
        start = self._fd.tell()
        chunk = self._fd.read()
        if not chunk:
            self._torn = 0
            return []
        got, torn = D.split_lines("chain.ndjson", chunk, self._line_no + 1)
        cut = len(chunk) - torn
        self._line_no += chunk[:cut].count(b"\n")
        self._fd.seek(start + cut)
        self._torn = torn
        return got

    def _sealed_lines(self, lo: int, hi: int | None) -> list[D.RawLine]:
        """從封印卷補 seq 在 [lo, hi) 的行（錯過整卷時用）。"""
        out: list[D.RawLine] = []
        for p in D.volume_paths(self.dir):
            if p.name == "chain.ndjson":
                continue
            try:
                data = D.read_volume(p)
            except (OSError, EOFError, zlib.error):
                continue
            self._check_sealed(p.name, data)
            got, _ = D.split_lines(p.name, data)
            out.extend(ln for ln in got if ln.entry is not None and ln.entry.seq >= lo
                       and (hi is None or ln.entry.seq < hi))
        return out

    def _check_sealed(self, name: str, data: bytes) -> None:
        if name in self.sealed_seen:
            return
        self.sealed_seen.add(name)
        why = D.check_sealed_volume(name, data)
        if why:
            self.info["volume_errors"].append({"file": name, "reason": why})

    def load(self) -> None:
        t0 = time.perf_counter()
        self.head = D._read_json(self.dir / "head.json")
        sealed: list[D.RawLine] = []
        for p in D.volume_paths(self.dir):
            if p.name == "chain.ndjson":
                continue
            try:
                data = D.read_volume(p)
            except (OSError, EOFError, zlib.error) as e:
                self.info["volume_errors"].append({"file": p.name, "reason":
                                                   f"volume {p.name} unreadable ({type(e).__name__})"})
                continue
            self._check_sealed(p.name, data)
            got, _ = D.split_lines(p.name, data)
            sealed.extend(got)
        # 先讀封印卷再開活動卷：中間剛好封卷的話，漏掉的那一卷照 seq 缺口回頭補（不會重讀同一卷）
        active = self._drain() if self._open_active() else []
        with self.lock:
            self._ingest(sealed + active)
            self._refresh(full=True)
        self.load_s = time.perf_counter() - t0

    def _ingest(self, new: list[D.RawLine]) -> list[dict[str, Any]]:
        """新行 → 去重、補缺口、驗、解碼。回傳新列。"""
        added: list[dict[str, Any]] = []
        last = self.lines[-1].entry.seq if self.lines and self.lines[-1].entry else 0
        queue = list(new)
        while queue:
            ln = queue.pop(0)
            e = ln.entry
            if e is not None and isinstance(e.seq, int):
                # 不照 seq 去重：同一個 inode 只讀一次，重複的 seq 是鏈上真的有，交給驗證器標出來
                if e.seq > last + 1 and ln.file == "chain.ndjson":
                    back = self._sealed_lines(last + 1, e.seq)
                    if back:
                        queue = back + [ln] + queue
                        continue
                last = max(last, e.seq)
            if e is not None and e.type == "volume_seal":
                self._relabel(e.payload or {}, ln)
            ok = self.verifier.feed(ln)
            fb = self.verifier.first_bad
            here = (not ok and fb is not None and fb.get("file") == ln.file and fb.get("line") == ln.line)
            self.decoder.learn(ln)
            row = self.decoder.row(ln, "ok" if ok else ("bad" if here else "after_break"))
            row["raw_id"] = str(len(self.lines))
            row["idx"] = len(self.rows)
            self.lines.append(ln)
            self.rows.append(row)
            self._link_check(row)
            added.append(row)
        return added

    def _relabel(self, seal: dict[str, Any], seal_line: D.RawLine) -> None:
        """封卷了：活動卷裡讀到的那幾行，src 的卷檔名改成封印後的名字（行號不變）。"""
        name = str(seal.get("sealed_file") or "")
        if not name or seal_line.file != "chain.ndjson":
            return
        lo, hi = seal.get("first_seq"), seal.get("last_seq")
        seal_line.file = name
        moved = self._plain_sealed.setdefault(name, [])
        for ln, r in zip(reversed(self.lines), reversed(self.rows)):
            s = ln.entry.seq if ln.entry else None
            if ln.file != "chain.ndjson" or s is None:
                continue
            if isinstance(lo, int) and isinstance(hi, int) and lo <= s <= hi:
                ln.file = name
                r["src"]["file"] = name
                r["_rev"] = self.version + 1
                moved.append((ln, r))
            elif isinstance(lo, int) and s < lo:
                break

    def _settle_sealed(self) -> bool:
        """封卷後 Recorder 會把明文卷壓成 `.gz`：壓好了就把 src 的檔名跟著改，並對它跑封印檢查。"""
        changed = False
        for name in list(self._plain_sealed):
            gz = self.dir / (name + ".gz")
            if (self.dir / name).exists() or not gz.exists():
                continue
            for ln, r in self._plain_sealed.pop(name):
                ln.file = gz.name
                r["src"]["file"] = gz.name
                r["_rev"] = self.version + 1
            try:
                self._check_sealed(gz.name, D.read_volume(gz))
            except (OSError, EOFError, zlib.error) as e:
                self.info["volume_errors"].append({"file": gz.name, "reason":
                                                   f"volume {gz.name} unreadable ({type(e).__name__})"})
            changed = True
        return changed

    def _link_check(self, r: dict[str, Any]) -> None:
        key = D._session_key(r.get("who"))
        if r["type"] == "prompt" and r.get("action") == "request" and key:
            self._pending_checks.pop(key, None)     # 同 `decode.link_checks`：驗收只看當前要求
        elif r["type"] == "step" and key:
            r["check_seq"] = None
            self._pending_checks.setdefault(key, []).append(r)
        elif r["type"] == "review" and key:
            for s in self._pending_checks.pop(key, []):
                s["check_seq"] = r["seq"]
                s["check_result"] = r["result"]
                s["_rev"] = self.version + 1

    def _refresh(self, full: bool = False) -> list[dict[str, Any]]:
        """重算回合、agent 樹、驗鏈結論；回傳有變的回合。"""
        for r in self.decoder.patched:
            r["_rev"] = self.version + 1
        self.decoder.patched.clear()
        self.turns = D.build_turns(self.rows)
        changed = []
        for t in self.turns:
            j = json.dumps(t, ensure_ascii=False, sort_keys=True, default=str)
            if full or self._turn_json.get(t["id"]) != j:
                self._turn_json[t["id"]] = j
                self._turn_rev[t["id"]] = self.version + 1
                changed.append(t)
        self.agents = D.agent_tree(self.rows, self.live)
        self.signed_live = D.signed_live(self.rows)
        info = dict(self.info, torn_bytes=self._torn)
        self.verify, _ = D.verify_lines(self.lines, info, None, self.trust, head=self.head,
                                        verifier=self.verifier)
        self.verify["mode"] = "啟動時全驗一次，之後每一行增量驗"
        collapsed = sum(1 for r in self.rows if r["collapsed"])
        self.counts = {"raw": len(self.lines), "rows": len(self.rows) - collapsed,
                       "collapsed": collapsed,
                       "volumes": len(D.volume_paths(self.dir)), "torn_bytes": self._torn}
        self.version += 1
        if full:
            for r in self.rows:
                r["_rev"] = self.version
        return changed

    def poll(self) -> bool:
        """吃新行、看要不要換卷、看 state.json；有變就升版並通知 SSE。"""
        new = self._drain()
        p = self.dir / "chain.ndjson"
        try:
            ino: int | None = os.stat(p).st_ino
        except OSError:
            ino = None
        if self._fd is None or (ino is not None and ino != self._ino):
            new += self._drain()          # 舊卷讀乾淨再換（封卷改名後 fd 還指著舊 inode）
            if self._torn:
                self.info.setdefault("notes", []).append("rotated volume ended with a partial line")
            if ino is not None and self._open_active():
                fresh = self._drain()
                last = self.lines[-1].entry.seq if self.lines and self.lines[-1].entry else 0
                first = fresh[0].entry if fresh else None
                if first is not None and first.type == "trace_genesis" and self.lines:
                    # 舊鏈被 `Recorder.set_aside` 改名留存、新鏈從創世開始：整個重載（不拿新鏈去接舊鏈）
                    self._reload()
                    return True
                if first is not None and isinstance(first.seq, int) and first.seq <= last \
                        and not new:
                    self._reload()
                    return True
                new += fresh
        live_changed = False
        try:
            m: int | None = os.stat(self.dir / "state.json").st_mtime_ns
        except OSError:
            m = None
        if m != self._state_mtime:
            self._state_mtime = m
            self.live = D.live_state(self.dir)
            live_changed = True
        with self.lock:
            settled = self._settle_sealed()
        if not new and not live_changed and not settled and self._torn == self.counts.get("torn_bytes"):
            return False
        with self.lock:
            for r in self._ingest(new):
                r["_rev"] = self.version + 1
            self._refresh()
            self.lock.notify_all()
        return True

    def _reload(self) -> None:
        """鏈換掉了（set aside 後重新開始）：狀態全部重建，版本號繼續往上，前端看到 `reset_version` 就重抓全量。"""
        v = self.version
        if self._fd is not None:
            self._fd.close()
        keep = (self.dir, self._objects_root, self.trust, self.lock)
        self.__init__(keep[0], keep[1], keep[2])  # type: ignore[misc]
        self.lock = keep[3]
        self.version = v
        self.load()
        with self.lock:
            self.reset_version = self.version
            self.info.setdefault("notes", []).append("the trace was set aside and restarted from a new genesis")
            self.verify.setdefault("notes", []).append("the trace was set aside and restarted from a new genesis")
            self.lock.notify_all()

    # ------------------------------------------------------------------ 給前端
    def _head(self) -> dict[str, Any]:
        ws = None
        if self.lines and self.lines[0].entry is not None and self.lines[0].entry.type == "trace_genesis":
            ws = D.mask(str((self.lines[0].entry.payload or {}).get("workspace") or ""))
        return {"schema": D.SCHEMA, "project": self.dir.name, "workspace": ws,
                "verify": self.verify, "same_user_key_limit": D.SAME_USER_KEY_LIMIT,
                "counts": self.counts, "agents": self.agents, "live": self.live,
                "signed_live": self.signed_live,
                "labels": {"unsigned": D.UNSIGNED, "self_reported": D.SELF_REPORTED,
                           "unknown": D.UNKNOWN, "actions": D.ACTIONS, "results": D.RESULTS},
                "version": self.version, "reset_version": self.reset_version, "live_mode": True}

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            out = self._head()
            out["events"] = [_public(r) for r in self.rows]
            out["turns"] = self.turns
            out["blob_previews"] = {}
            return out

    def delta(self, since: int) -> dict[str, Any]:
        with self.lock:
            out = self._head()
            out["rows"] = [_public(r) for r in self.rows if r.get("_rev", 0) > since]
            out["turns"] = [t for t in self.turns if self._turn_rev.get(t["id"], 0) > since]
            out["since"] = since
            return out

    def raw(self, rid: str) -> str | None:
        try:
            i = int(rid)
        except ValueError:
            return None
        with self.lock:
            if 0 <= i < len(self.lines):
                return D.mask(self.lines[i].raw.decode("utf-8", errors="replace"))
        return None

    def wait(self, since: int, timeout: float) -> int:
        with self.lock:
            if self.version <= since:
                self.lock.wait(timeout)
            return self.version

    def close(self) -> None:
        if self._fd is not None:
            self._fd.close()
            self._fd = None


def _public(r: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in r.items() if not k.startswith("_")}


LIVE_JS = r"""
(function(){var root=document.getElementById('app');var D=null;var since=0;var openCards={};
function remember(){document.querySelectorAll('details.card').forEach(function(d,i){var id=d.getAttribute('data-turn');if(id)openCards[id]=d.open})}
function draw(){remember();VacantRender.render(root,D);document.querySelectorAll('details.card').forEach(function(d){var id=d.getAttribute('data-turn');if(openCards[id]){d.open=true}});
 var s=document.getElementById('live-status');if(!s){s=document.createElement('div');s.id='live-status';s.className='small muted';root.firstChild.appendChild(s)}
 s.textContent='即時 · 版本 '+D.version+' · '+new Date().toLocaleTimeString()}
function apply(u){if(!D)return;if(u.reset_version&&u.reset_version>since&&u.reset_version!==D.reset_version){location.reload();return}
 (u.rows||[]).forEach(function(r){D.events[r.idx]=r});
 if(u.turns){var tb={};D.turns.forEach(function(t,i){tb[t.id]=i});u.turns.forEach(function(t){var i=tb[t.id];if(i===undefined)D.turns.push(t);else D.turns[i]=t})}
 ['verify','counts','agents','live','version','workspace'].forEach(function(k){D[k]=u[k]});since=u.version;draw()}
fetch('/api/snapshot').then(function(r){return r.json()}).then(function(s){D=s;since=s.version;draw();
 var es=new EventSource('/events?since='+since);es.addEventListener('update',function(ev){apply(JSON.parse(ev.data))})})})();
"""

_PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vacant 即時 · {title}</title><style>{css}</style></head>
<body><div id="app"><header><h1>Vacant 即時</h1><div class="muted">載入中…</div></header></div>
<script>{js}
{live}
</script></body></html>
"""


def page(title: str) -> str:
    return _PAGE.format(title=title.replace("<", "").replace("&", ""), css=CSS, js=RENDER_JS,
                        live=LIVE_JS)


class _Handler(_BoardHandler):
    server_version = "vacant-watch"
    tail: ProjectTail

    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            self._json({"error": "only served to localhost"}, 403)
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        tail = self.server.tail  # type: ignore[attr-defined]
        try:
            if u.path in ("/", "/index.html"):
                self._send(200, page(tail.dir.name).encode("utf-8"), "text/html; charset=utf-8")
            elif u.path == "/api/snapshot":
                body = data_json(tail.snapshot()).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            elif u.path == "/api/raw":
                t = tail.raw((q.get("id") or [""])[0])
                self._json({"raw": t} if t is not None else {"error": "no such line"},
                           200 if t is not None else 404)
            elif u.path == "/api/blob":
                sha = (q.get("sha") or [""])[0]
                t = tail.blobs.text(sha) if _SHA.match(sha) else None
                self._json({"text": t} if t is not None else {"error": "not in object store"},
                           200 if t is not None else 404)
            elif u.path == "/events":
                self._sse(tail, int((q.get("since") or ["0"])[0] or 0))
            else:
                self._json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa: BLE001 — 面板不該因為一個壞檔掛掉
            self._json({"error": f"{type(e).__name__}: {e}"[:300]}, 500)

    def _sse(self, tail: ProjectTail, since: int) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        stop = self.server.stopping  # type: ignore[attr-defined]
        while not stop.is_set():
            v = tail.wait(since, 10.0)
            if v > since:
                d = tail.delta(since)
                since = d["version"]
                msg = "event: update\nid: %d\ndata: %s\n\n" % (since, data_json(d))
            else:
                msg = ": keepalive\n\n"
            self.wfile.write(msg.encode("utf-8"))
            self.wfile.flush()


class WatchServer:
    """一個行程：HTTP 執行緒＋輪詢執行緒，共用一個 `ProjectTail`。"""

    def __init__(self, project_dir: pathlib.Path, *, port: int = DEFAULT_PORT,
                 objects_root: pathlib.Path | None = None, trust: Any = None,
                 poll_s: float = POLL_S) -> None:
        from http.server import ThreadingHTTPServer
        self.tail = ProjectTail(project_dir, objects_root, trust)
        self.tail.load()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.tail = self.tail  # type: ignore[attr-defined]
        self.stopping = threading.Event()
        self.httpd.stopping = self.stopping  # type: ignore[attr-defined]
        self.poll_s = poll_s
        self._threads: list[threading.Thread] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def _poll_loop(self) -> None:
        while not self.stopping.wait(self.poll_s):
            try:
                self.tail.poll()
            except Exception:  # noqa: BLE001 — 一次讀壞不該讓畫面停住；下一輪再讀
                pass

    def start(self) -> None:
        for fn in (self._poll_loop, self.httpd.serve_forever):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self.stopping.set()
        with self.tail.lock:
            self.tail.lock.notify_all()
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tail.close()


def find_project(start: str | os.PathLike, exact_first: bool = False) -> pathlib.Path:
    """從工作區或它的子目錄找病歷：契約的專案、掛鉤用的專案根（`capture.workspace_for`／
    `project_root`），最後才是目錄本身；第一個有病歷的就是。都沒有 ⇒ 回目錄本身的（之後報沒有病歷）。
    `exact_first`（人明講 `--workspace`）⇒ 目錄本身有病歷就先用它，不被上層專案根的病歷蓋過。"""
    from .intake import contract as C
    from .trace import capture as CAP
    here = pathlib.Path(start).resolve()
    cands: list[pathlib.Path] = [here] if exact_first else []
    try:
        cp = C.find(here)
        if cp is not None:
            cands.append(pathlib.Path(C.load(cp).base_dir))
    except Exception:  # noqa: BLE001 — 讀不動的契約不擋人看病歷
        pass
    try:
        ws = CAP.workspace_for(str(here))
        if ws is not None:
            cands.append(ws)
    except Exception:  # noqa: BLE001
        pass
    cands += [CAP.project_root(str(here)), here]
    for c in cands:
        pdir = D.find_project_dir(c)
        if D.volume_paths(pdir):
            return pdir
    return D.find_project_dir(here)


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys
    import webbrowser

    ap = argparse.ArgumentParser(prog="vacant watch",
                                 description="即時看 agent 正在做什麼（只讀；只開在 127.0.0.1）")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"埠（預設 {DEFAULT_PORT}）")
    ap.add_argument("--open", action="store_true", help="啟動後用瀏覽器打開")
    ap.add_argument("--workspace", metavar="DIR", help="看這個工作區的病歷（預設：目前目錄）")
    ap.add_argument("--project-dir", metavar="DIR", help="直接指定病歷目錄")
    ap.add_argument("--objects-dir", metavar="DIR")
    args = ap.parse_args(argv)
    from .intake import keys as _keys
    if args.project_dir:
        pdir = pathlib.Path(args.project_dir)
    else:
        pdir = find_project(args.workspace or os.getcwd(), exact_first=bool(args.workspace))
    if not D.volume_paths(pdir):
        print(f"[vacant] no trace yet at {D.mask(str(pdir))} (tracing starts when the agent runs "
              f"under Vacant); run `vacant watch` again after the first step", file=sys.stderr)
        return 2
    try:
        srv = WatchServer(pdir, port=args.port, trust=_keys.Trust.load(),
                          objects_root=pathlib.Path(args.objects_dir) if args.objects_dir else None)
    except OSError as e:
        print(f"[vacant] cannot listen on 127.0.0.1:{args.port} ({e}); "
              f"try another: vacant watch --port <port>", file=sys.stderr)
        return 2
    print(f"[vacant] watch → {srv.url}   (read-only, this machine only; Ctrl-C to stop)")
    print(f"[vacant] {srv.tail.verify.get('summary')} · loaded {srv.tail.counts.get('raw')} entries "
          f"in {srv.tail.load_s:.2f}s")
    srv.start()
    if args.open:
        try:
            webbrowser.open(srv.url)
        except Exception:  # noqa: BLE001
            pass
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        srv.stop()
    return 0
