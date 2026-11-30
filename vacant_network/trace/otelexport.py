"""解碼結果 → OTLP/JSON（`vacant trace export --otel FILE`）：互通示範，離線寫檔。

輸入是 `decode.decode_project` 的結果（只讀；不連網、不上傳、不改任何紀錄）。輸出是一份
`ExportTraceServiceRequest` 的 JSON 編碼（opentelemetry-proto 1.11.1 `docs/specification.md`
「JSON Protobuf Encoding」：traceId／spanId 用十六進位、int64 寫成十進位字串、enum 寫整數），
寫成單行，另外在頂層多一個 `vacant` 物件放鏈驗證結論與對帳數字。

對應（OpenTelemetry GenAI semantic conventions v0.1.0，狀態 Development；
https://github.com/open-telemetry/semantic-conventions-genai ，查閱 2026-11-30）：

- 一個工作階段＝一個 trace，根 span `vacant.session`（Vacant 自訂，不是 GenAI 操作）。
- 一個回合（人的一個要求到交件）＝`invoke_agent` span（主 agent；kind INTERNAL）。
- 一筆 `step`＝`execute_tool {gen_ai.tool.name}` span。
- 子 agent＝`invoke_agent {agent_type}` span。父 span 只用鏈上有的 `prompt.spawned_by`
  （叫它的那一個工具呼叫）；對不到就掛在回合下，並標 `vacant.parent.resolved=false`。
  `state.json` 的 children 沒有簽章，不拿來當父子關係。
- 其餘每一列（要求、驗收退回／放行交件、finding、flag、缺口、工作階段結束……）＝所屬 span 的
  span event，名稱 `vacant.*`。被解碼器收起的維護列（`counts.collapsed`）不匯出，只計數。
- 每個 span／event 都帶 `vacant.src.seq`、`vacant.src.sha256`（原始行的 sha256）、
  `vacant.src.bytes`，指回鏈上的那一行；結構 span（工作階段、回合、子 agent）指向它的第一列。

內容預設不匯出：提示文字、指令、工具輸入／輸出、檔案路徑、finding 的說明都只留
物件庫雜湊與位元組數；`include_content=True`（`--include-content`）才放 `decode.mask` 遮罩後的內容。

誠實邊界：OTLP 沒有簽章欄位。匯出檔是鏈的一個投影，**簽章鏈不跟著過去**——收件端看到的 span
可以被任何人改寫而不留痕；要查核仍要回到原始卷檔跑 `vacant trace verify`，用
`vacant.src.sha256` 對回那一行。span id／trace id 是由原始行雜湊確定性算出來的，同一條鏈匯出兩次結果相同。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from . import decode as DEC

SCHEMA = "vacant-otel/1"
GENAI_SEMCONV = {"name": "OpenTelemetry GenAI semantic conventions", "version": "v0.1.0",
                 "stability": "Development",
                 "url": "https://github.com/open-telemetry/semantic-conventions-genai",
                 "consulted": "2026-11-30"}
OTLP_PROTO = {"version": "1.11.1", "url": "https://github.com/open-telemetry/opentelemetry-proto"}
KIND_INTERNAL = 1
STATUS_ERROR = 2

SIGNATURE_NOTE = ("OTLP 沒有簽章欄位：這份檔是簽章鏈的投影，簽章與 hash 鏈不跟著過去。"
                  "要查核請回到原始卷檔跑 `vacant trace verify`，用 vacant.src.sha256 對回原始行。")

_EVENT_NAMES = {"unrecorded_change": "vacant.gap.unrecorded_change", "finding": "vacant.finding",
                "flag": "vacant.flag", "session_closed": "vacant.session_closed",
                "transcript": "vacant.transcript", "malformed": "vacant.malformed"}


# ---------------------------------------------------------------- OTLP/JSON 小工具

def _val(v: Any) -> dict[str, Any]:
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, (list, tuple)):
        return {"arrayValue": {"values": [_val(x) for x in v]}}
    return {"stringValue": DEC.mask(str(v))}


def _attrs(d: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"key": k, "value": _val(v)} for k, v in d.items() if v is not None]


def _hex(seed: str, n: int) -> str:
    h = hashlib.sha256(seed.encode()).hexdigest()[:n]
    return h if h.strip("0") else "1".rjust(n, "0")      # 全零的 id 不合法


def _ns(ms: Any) -> int | None:
    return int(ms) * 1_000_000 if isinstance(ms, (int, float)) and not isinstance(ms, bool) else None


# ---------------------------------------------------------------- 建樹

class _Span:
    def __init__(self, trace_id: str, seed: str, name: str, attrs: dict[str, Any],
                 row: dict[str, Any] | None, start: int | None, end: int | None):
        self.trace_id = trace_id
        self.span_id = _hex(f"{trace_id}|{seed}", 16)
        self.name = name
        self.attrs = attrs
        self.row = row
        self.start, self.end = start, end
        self.parent: _Span | None = None
        self.children: list[_Span] = []
        self.events: list[dict[str, Any]] = []
        self.links: list[dict[str, Any]] = []
        self.status: dict[str, Any] = {}

    def add(self, child: "_Span") -> "_Span":
        child.parent = self
        self.children.append(child)
        return child

    def settle(self) -> tuple[int | None, int | None]:
        """父 span 撐開到蓋住所有子 span 與 event；沒有時間的跟父的開頭。"""
        lo = [x for x in (self.start, self.end) if x is not None]
        for c in self.children:
            cs, ce = c.settle()
            lo += [x for x in (cs, ce) if x is not None]
        lo += [e["_t"] for e in self.events if e["_t"] is not None]
        if lo:
            self.start = min(lo) if self.start is None else min(self.start, *lo)
            self.end = max(lo) if self.end is None else max(self.end, *lo)
        return self.start, self.end

    def fill(self, t: int) -> None:
        self.start = t if self.start is None else self.start
        self.end = self.start if self.end is None else self.end
        for e in self.events:
            if e["_t"] is None:
                e["_t"] = self.start
        for c in self.children:
            c.fill(self.start)

    def walk(self) -> list["_Span"]:
        out = [self]
        for c in self.children:
            out += c.walk()
        return out

    def to_json(self) -> dict[str, Any]:
        sp: dict[str, Any] = {"traceId": self.trace_id, "spanId": self.span_id}
        if self.parent:
            sp["parentSpanId"] = self.parent.span_id
        sp.update(name=self.name, kind=KIND_INTERNAL,
                  startTimeUnixNano=str(self.start), endTimeUnixNano=str(self.end),
                  attributes=_attrs(self.attrs))
        evs = sorted(self.events, key=lambda e: (e["_t"], e["_i"]))
        if evs:
            sp["events"] = [{"timeUnixNano": str(e["_t"]), "name": e["name"],
                             "attributes": _attrs(e["attrs"])} for e in evs]
        if self.links:
            sp["links"] = self.links
        if self.status:
            sp["status"] = self.status
        return sp


class _Builder:
    def __init__(self, d: dict[str, Any], blobs: DEC.Blobs, include_content: bool,
                 raw_bytes: dict[tuple[Any, Any], int]):
        self.d = d
        self.blobs = blobs
        self.content = include_content
        self.raw_bytes = raw_bytes
        rows = d.get("events") or []
        self.rows = rows
        self.stream = next((r["src"]["entry_hash"] for r in rows if r.get("src", {}).get("entry_hash")),
                           None) or str(d.get("project"))
        self.roots: dict[str | None, _Span] = {}
        self.step_span: dict[tuple[str | None, str], _Span] = {}
        self.turn_span: dict[int, _Span] = {}
        self.n_row_spans = 0
        self.n_row_events = 0
        self.unresolved_parents = 0
        self.turns_not_exported = 0

    # ---- 共用屬性
    def src(self, row: dict[str, Any] | None) -> dict[str, Any]:
        if not row:
            return {}
        s = row.get("src") or {}
        return {"vacant.src.seq": s.get("seq"), "vacant.src.sha256": s.get("sha256"),
                "vacant.src.file": s.get("file"), "vacant.src.line": s.get("line"),
                "vacant.src.bytes": self.raw_bytes.get((s.get("file"), s.get("line"))),
                "vacant.src.verify": row.get("verify")}

    def blob_attrs(self, prefix: str, sha: Any) -> dict[str, Any]:
        if not sha:
            return {}
        b = self.blobs.get(sha)
        return {f"{prefix}.sha256": sha, f"{prefix}.bytes": len(b) if b is not None else None,
                f"{prefix}.available": b is not None}

    def blob_text(self, sha: Any) -> str | None:
        b = self.blobs.get(sha)
        return None if b is None else DEC.mask(b.decode("utf-8", errors="replace"))

    def who(self, row: dict[str, Any] | None) -> dict[str, Any]:
        w = (row or {}).get("who") or {}
        out = {"gen_ai.conversation.id": w.get("session"), "vacant.agent.platform": w.get("platform"),
               "vacant.agent.role": w.get("role")}
        if w.get("model"):
            out["vacant.agent.model.claimed"] = w.get("model")      # agent 自報，未查核
        return out

    def trace_id(self, key: str | None) -> str:
        return _hex(f"{self.stream}|session|{key}", 32)

    def root(self, key: str | None, first: dict[str, Any] | None) -> _Span:
        if key not in self.roots:
            name = "vacant.session" if key else "vacant.project"
            attrs = {"vacant.span.kind": "session" if key else "project", "vacant.session.key": key,
                     **(self.who(first) if key else {}), **self.src(first)}
            attrs.pop("vacant.agent.role", None)
            self.roots[key] = _Span(self.trace_id(key), f"root|{key}", name, attrs, first,
                                    _ns((first or {}).get("t_ms")), None)
        return self.roots[key]

    # ---- 列 → span／event
    def step(self, parent: _Span, row: dict[str, Any]) -> _Span:
        tool = row.get("tool") or "unknown"
        t_end = _ns(row.get("t_ms"))
        dur = row.get("dur_ms")
        t_start = t_end - int(dur) * 1_000_000 if t_end is not None and isinstance(dur, int) and dur >= 0 \
            else t_end
        attrs: dict[str, Any] = {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": tool,
                                 "gen_ai.tool.call.id": row.get("step"), **self.who(row),
                                 "vacant.span.kind": "step", "vacant.action": row.get("action"),
                                 "vacant.result": row.get("result"),
                                 "vacant.observed_by": row.get("observed_by"),
                                 "vacant.reads.count": len(row.get("reads") or []),
                                 "vacant.writes.count": len(row.get("writes") or []),
                                 "vacant.flags": row.get("flags") or None,
                                 "vacant.duration.recorded": isinstance(dur, int),
                                 **self.src(row)}
        blobs = row.get("blobs") or {}
        attrs.update(self.blob_attrs("vacant.input", blobs.get("input_blob")))
        attrs.update(self.blob_attrs("vacant.output", blobs.get("output_blob")))
        if self.content:
            attrs.update({"gen_ai.tool.call.arguments": self.blob_text(blobs.get("input_blob")),
                          "gen_ai.tool.call.result": self.blob_text(blobs.get("output_blob")),
                          "vacant.object": row.get("object") or None,
                          "vacant.reads": row.get("reads") or None,
                          "vacant.writes": row.get("writes") or None,
                          "vacant.error.preview": row.get("error")})
        sp = parent.add(_Span(parent.trace_id, f"step|{row['src']['sha256']}|{row.get('idx')}",
                              f"execute_tool {tool}", attrs, row, t_start, t_end))
        if row.get("result") in ("fail", "blocked"):
            sp.attrs["error.type"] = "vacant.denied" if row["result"] == "blocked" else "_OTHER"
            sp.status = {"code": STATUS_ERROR}
            if self.content and row.get("error"):
                sp.status["message"] = DEC.mask(str(row["error"]))
        if row.get("step"):
            self.step_span[(parent.trace_id, str(row["step"]))] = sp
        self.n_row_spans += 1
        return sp

    def event(self, span: _Span, row: dict[str, Any]) -> None:
        typ = row.get("type")
        attrs: dict[str, Any] = {"vacant.event.type": typ, **self.src(row)}
        name = _EVENT_NAMES.get(str(typ), f"vacant.{typ}")
        if typ == "prompt":
            src = row.get("prompt_source")
            name = {"request": "vacant.request", "check": "vacant.feedback",
                    "subagent": "vacant.subagent_message"}.get(row.get("action") or "", "vacant.prompt")
            attrs["vacant.prompt.source"] = src
            attrs["vacant.prompt.spawned_by"] = row.get("spawned_by")
            sha = (row.get("blobs") or {}).get("text_blob")
            attrs.update(self.blob_attrs("vacant.prompt", sha))
            if self.content:
                attrs["vacant.prompt.text"] = self.blob_text(sha)
        elif typ == "review":
            c = row.get("check") or {}
            act = c.get("review_action")
            name = {"continue": "vacant.check.sent_back", "allow": "vacant.check.delivered"}.get(
                str(act), "vacant.check")
            attrs.update({"vacant.check.action": act, "vacant.check.round": c.get("round"),
                          "vacant.check.mode": c.get("mode"),
                          "vacant.check.result": row.get("result"),
                          "vacant.check.findings.count": len(c.get("findings") or []),
                          "vacant.check.finding_ids": [str(x) for x in c.get("finding_ids") or [] if x]
                          or None,
                          "vacant.check.resolved.count": len(c.get("resolved") or []),
                          "vacant.check.left_open.count": len(c.get("left_open") or [])})
            if self.content:
                attrs["vacant.check.findings"] = c.get("findings") or None
                attrs["vacant.check.summary"] = (row.get("object") or [None])[0]
        else:
            attrs["vacant.result"] = row.get("result")
            attrs["vacant.flags"] = row.get("flags") or None
            if self.content:
                attrs["vacant.object"] = row.get("object") or None
        attrs.update({k: v for k, v in self.who(row).items() if k != "gen_ai.conversation.id"})
        span.events.append({"_t": _ns(row.get("t_ms")), "_i": row.get("idx", 0), "name": name,
                            "attrs": attrs})
        self.n_row_events += 1

    def place(self, span: _Span, row: dict[str, Any]) -> None:
        if row.get("type") == "step":
            self.step(span, row)
        else:
            self.event(span, row)

    # ---- 回合與子 agent
    def turn(self, t: dict[str, Any], by_idx: dict[int, dict[str, Any]]) -> None:
        rows = [by_idx[i] for i in t.get("rows") or [] if i in by_idx and not by_idx[i].get("collapsed")]
        if not rows:                          # 只有被收起的列（例如收尾時的 model_usage）：不是一次 agent 呼叫
            self.turns_not_exported += 1
            return
        req = next((r for r in rows if r.get("seq") == t.get("request_seq")), None)
        first = req or (rows[0] if rows else None)
        root = self.root(t.get("session"), first)
        s = t.get("check_summary") or {}
        attrs = {"gen_ai.operation.name": "invoke_agent", **self.who(first),
                 "vacant.span.kind": "turn", "vacant.turn.id": t.get("id"),
                 "vacant.turn.request.recorded": req is not None,
                 "vacant.turn.ended_by": t.get("ended_by"),
                 "vacant.turn.steps": t.get("steps"), "vacant.turn.failures": t.get("failures"),
                 "vacant.turn.blocked": t.get("blocked"),
                 "vacant.check.sent_back.count": t.get("sent_back"),
                 "vacant.check.delivered": t.get("delivered") is not None,
                 "vacant.check.delivered.left_open.count":
                     (t.get("delivered") or {}).get("left_open") if isinstance(t.get("delivered"), dict)
                     else None,
                 "vacant.check.found.count": s.get("found"), "vacant.check.resolved.count": s.get("resolved"),
                 "vacant.turn.after_sendback_of": t.get("after_sendback_of"),
                 "vacant.turn.fixed_in_turn": t.get("fixed_in_turn"), **self.src(first)}
        attrs["vacant.agent.role"] = "main"
        ts = root.add(_Span(root.trace_id, f"turn|{t.get('id')}", "invoke_agent", attrs, first,
                            _ns(t.get("t_start")), _ns(t.get("t_end"))))
        self.turn_span[int(t["id"])] = ts
        subs: dict[str, _Span] = {}
        pending: list[tuple[_Span, dict[str, Any]]] = []
        for r in rows:
            ag = (r.get("who") or {}).get("agent")
            if not ag:
                pending.append((ts, r))
                continue
            if ag not in subs:
                subs[ag] = self.subagent(ts, ag, rows)
            pending.append((subs[ag], r))
        for sp, r in pending:                 # 先建好所有 step，子 agent 才找得到叫它的那一步
            if r.get("type") == "step":
                self.step(sp, r)
        for sp, r in pending:
            if r.get("type") != "step":
                self.event(sp, r)

    def subagent(self, ts: _Span, ag: str, rows: list[dict[str, Any]]) -> _Span:
        mine = [r for r in rows if (r.get("who") or {}).get("agent") == ag]
        atype = next(((r.get("who") or {}).get("agent_type") for r in mine
                      if (r.get("who") or {}).get("agent_type")), None)
        spawned = next((r.get("spawned_by") for r in mine if r.get("spawned_by")), None)
        attrs = {"gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": atype,
                 **self.who(mine[0]), "vacant.span.kind": "subagent", "vacant.agent.id": ag,
                 "vacant.parent.spawned_by": spawned, **self.src(mine[0])}
        sp = _Span(ts.trace_id, f"agent|{ts.span_id}|{ag}",
                   f"invoke_agent {atype}" if atype else "invoke_agent", attrs, mine[0], None, None)
        sp.attrs["_spawned"] = spawned
        ts.add(sp)
        return sp

    def reparent(self) -> None:
        """子 agent 改掛到鏈上 `spawned_by` 指的那一個工具呼叫；對不到就留在回合下並標明。"""
        for root in list(self.roots.values()):
            for sp in root.walk():
                if sp.attrs.get("vacant.span.kind") != "subagent":
                    continue
                spawned = sp.attrs.pop("_spawned", None)
                caller = self.step_span.get((sp.trace_id, str(spawned))) if spawned else None
                if caller is not None and caller is not sp and sp not in caller.walk()[1:] \
                        and caller not in sp.walk():
                    assert sp.parent is not None
                    sp.parent.children.remove(sp)
                    caller.add(sp)
                    sp.attrs["vacant.parent.resolved"] = True
                    sp.attrs["vacant.parent.via"] = "prompt.spawned_by"
                else:
                    sp.attrs["vacant.parent.resolved"] = False
                    sp.attrs["vacant.parent.via"] = "turn_fallback"
                    self.unresolved_parents += 1

    def links(self, turns: list[dict[str, Any]]) -> None:
        for t in turns:
            prev = t.get("after_sendback_of")
            ts = self.turn_span.get(int(t["id"]))
            ps = self.turn_span.get(int(prev)) if isinstance(prev, int) else None
            if ts and ps:
                ts.links.append({"traceId": ps.trace_id, "spanId": ps.span_id,
                                 "attributes": _attrs({"vacant.link.reason": "after_sendback_of"})})

    def build(self) -> list[_Span]:
        by_idx = {r["idx"]: r for r in self.rows if "idx" in r}
        in_turn: set[int] = set()
        turns = self.d.get("turns") or []
        for t in turns:
            in_turn.update(t.get("rows") or [])
            self.turn(t, by_idx)
        for r in self.rows:                   # 不屬於任何回合的列：掛在工作階段（或專案）根上
            if r.get("collapsed") or r.get("idx") in in_turn:
                continue
            w = r.get("who") or {}
            key = f"{w['platform']}:{w['session']}" if w.get("platform") and w.get("session") else None
            self.place(self.root(key, r), r)
        self.reparent()
        self.links(turns)
        roots = list(self.roots.values())
        for root in roots:
            root.settle()
            root.fill(root.start if root.start is not None else 0)
            root.settle()
        return roots


def _raw_bytes(d: dict[str, Any], project_dir: Any) -> dict[tuple[Any, Any], int]:
    if project_dir is None:
        return {}
    lines, _ = DEC.read_chain(project_dir)
    return {(ln.file, ln.line): len(ln.raw) for ln in lines}


def build_otlp(d: dict[str, Any], *, blobs: DEC.Blobs | None = None, include_content: bool = False,
               project_dir: Any = None) -> dict[str, Any]:
    """解碼結果 → `{"resourceSpans": [...], "vacant": {...}}`。純函式，只讀。"""
    from .. import __version__
    b = _Builder(d, blobs or DEC.Blobs(None), include_content, _raw_bytes(d, project_dir))
    roots = b.build()
    spans = [sp.to_json() for root in roots for sp in root.walk()]
    v = d.get("verify") or {}
    bad = v.get("first_bad") or {}
    counts = d.get("counts") or {}
    chain = {"ok": bool(v.get("ok")), "summary": v.get("summary"),
             "entries_verified": v.get("entries_verified"), "first_bad": bad or None,
             "notes": v.get("notes") or [], "ledger_anchor": v.get("ledger_anchor"),
             "same_user_key_limit": d.get("same_user_key_limit")}
    resource = {"service.name": "vacant", "vacant.project": d.get("project"),
                "vacant.export.schema": SCHEMA, "vacant.export.content_included": include_content,
                "vacant.chain.ok": chain["ok"], "vacant.chain.summary": chain["summary"],
                "vacant.chain.entries_verified": chain["entries_verified"],
                "vacant.chain.first_bad.seq": bad.get("seq"), "vacant.chain.first_bad.file": bad.get("file"),
                "vacant.chain.first_bad.line": bad.get("line"),
                "vacant.chain.first_bad.reason": bad.get("reason") or bad.get("why")}
    structural = {"session": 0, "project": 0, "turn": 0, "subagent": 0}
    for root in roots:
        for sp in root.walk():
            k = sp.attrs.get("vacant.span.kind")
            if k in structural:
                structural[str(k)] += 1
    return {
        "resourceSpans": [{
            "resource": {"attributes": _attrs(resource)},
            "scopeSpans": [{"scope": {"name": "vacant_network.trace.otelexport", "version": __version__},
                            "spans": spans}],
        }],
        "vacant": {
            "schema": SCHEMA, "decoded_schema": d.get("schema"), "project": d.get("project"),
            "chain": DEC._mask_obj(chain), "signatures": SIGNATURE_NOTE,
            "content_included": include_content,
            "semconv": GENAI_SEMCONV, "otlp": OTLP_PROTO,
            "counts": {"decoded_raw": counts.get("raw"), "decoded_rows": counts.get("rows"),
                       "collapsed_not_exported": counts.get("collapsed"),
                       "rows_as_spans": b.n_row_spans, "rows_as_span_events": b.n_row_events,
                       "structural_spans": structural, "spans": len(spans),
                       "traces": len(roots), "subagent_parent_unresolved": b.unresolved_parents,
                       "turns_only_collapsed_not_exported": b.turns_not_exported},
        },
    }


def dumps(doc: dict[str, Any]) -> str:
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"
