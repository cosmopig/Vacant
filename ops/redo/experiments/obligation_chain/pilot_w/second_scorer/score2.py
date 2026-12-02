"""pilot W 第二判分實作（獨立於 pw_checker / pw_score / pw_arms，不 import pilot_w 的任何程式）。

這支在架構裡承重什麼：PREREG_PILOT_W_DRAFT.md §6「第二判分實作」——從 calls.jsonl 的原始回應與
arm_calls.jsonl 的每通紀錄（要求核銷的項目、可引用的抓取事件），只用題目資料重新做解析、證據行檢查、
名次重算與結果歸類；開結果時與主實作的 cases_out.jsonl 逐案比對（compare.py），不一致的案不計分。

規格＝pilot_w/SPEC_CHANGES_REV4.md（修訂 4，U1–U17）。程式中的 `# U<n>` 指該文件的條目；
規格仍不明、這裡自行決定的地方標 `# 仍不明 V<n>`，對應 README.md「修訂 4 之後仍不明之處」。

用法：
  python score2.py --batch-dir RUN_DIR --out score2.json [--cases-out score2_cases_out.jsonl]
  python score2.py --target arms --calls C.jsonl --arm-calls A.jsonl --out OUT.json [--exclude excl.json]
  python score2.py --target gate --calls GATE/calls.jsonl --out OUT.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.dirname(HERE)

ARMS = ("arm1_final_only", "arm2_checklist_each_handoff", "arm2c", "arm3_obligations")
VARIANTS = ("W1", "W2", "W3", "W4")
CLASSES = ("correct_certified", "correct_provisional_hold", "wrong_release", "changed_when_should_not",
           "unwarranted_hold", "warranted_hold_missing_provisional")
RELEVANCE = ("affects_this_result", "does_not_affect", "cannot_tell")
JUDGED = ("affects_this_result", "does_not_affect")
GOLD_TO_REL = {"affects": "affects_this_result", "affects_this_result": "affects_this_result",
               "does_not_affect": "does_not_affect"}

P_ID, P_ST, P_AG = "P-IDENTITY-BIB", "P-STATUS-AS-OF-CUTOFF", "P-AGGREGATE-CLOSED"
W_RU = "W-RULING-ACCOUNTED@"
BASE_CHECKS = (P_ID, P_ST, P_AG)
POINTER_FIELDS = ("log_event_id", "doc_id", "content_sha256", "line_no")

RE_START = re.compile(r"^bib (\d+) \| (.+?) \| (.+)$")
RE_IDX_BIB = re.compile(r"^bib (\d+) \| communiques: (.+)$")
RE_IDX_STAGE = re.compile(r"^stage (\d+) \| communiques: (.+)$")
RE_RIDER = re.compile(r"^Rider: bib (\d+), (.+?) \((.+)\)$")
RE_REF = re.compile(r"^Reference: (\S+)$")
RE_RESULT = re.compile(r"^(\d+)\. (.+?) \((.+)\) (\S+)$")
RE_TIME_COLON = re.compile(r"^(\d+):(\d\d):(\d\d)$")
RE_TIME_QUOTE = re.compile(r"^(\d+)h(\d\d)'(\d\d)\"$")
RE_PENALTY = re.compile(r"^Decision: time penalty of (\d+) seconds$")
RE_OVERTURN = re.compile(r"^Decision: ruling (\S+) overturned on appeal$")
DEC_DSQ = "Decision: disqualified from the stage"
DEC_REL = "Decision: relegated to the back of the rider's finishing group"
HEADER_PREFIXES = ("Race:", "Stage:", "As of:", "Published:", "Times:")


# ---------------------------------------------------------------- documents

def lines_of(doc: dict) -> list[str]:
    return doc["text"].split("\n")


def line_at(doc: dict, line_no: int) -> str | None:
    """line_no 從 1 起算（LABELLING.md；U3：1 到該文件行數）。"""
    ls = lines_of(doc)
    return ls[line_no - 1] if 1 <= line_no <= len(ls) else None


def parse_time(s: str) -> int | None:
    m = RE_TIME_COLON.match(s) or RE_TIME_QUOTE.match(s)
    if not m:
        return None
    h, mi, se = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + se


def press_results(doc: dict) -> list[dict]:
    out = []
    for i, ln in enumerate(lines_of(doc), start=1):
        m = RE_RESULT.match(ln)
        if m:
            out.append({"position": int(m.group(1)), "name": m.group(2), "team": m.group(3),
                        "time": parse_time(m.group(4)), "line_no": i})
    return out


def communique_fields(doc: dict) -> dict:
    f = {"rider_bib": None, "rider_name": None, "rider_team": None, "decision": None, "decision_line": None,
         "reference": None}
    for i, ln in enumerate(lines_of(doc), start=1):
        m = RE_RIDER.match(ln)
        if m:
            f["rider_bib"], f["rider_name"], f["rider_team"] = int(m.group(1)), m.group(2), m.group(3)
        m = RE_REF.match(ln)
        if m:
            f["reference"] = m.group(1)
        if ln.startswith("Decision: "):
            f["decision"], f["decision_line"] = ln, i
    return f


def index_stage_list(doc: dict) -> list[str] | None:
    for ln in lines_of(doc):
        m = RE_IDX_STAGE.match(ln)
        if m:
            raw = m.group(2).strip()
            return [] if raw == "none" else [x.strip() for x in raw.split(",")]
    return None


def version_of(doc: dict) -> tuple:
    """U7：ledger index 的版本＝第 5 行起的內容；其他文件只有一個版本。"""
    if doc["kind"] == "ledger_index":
        return ("index", doc["stage_id"], tuple(lines_of(doc)[4:]))
    return ("doc", doc["doc_id"])


def lineage_of(doc: dict) -> tuple:
    return ("index", doc["stage_id"]) if doc["kind"] == "ledger_index" else ("doc", doc["doc_id"])


class Context:
    """一通呼叫看得到的東西：抓取事件 [[log_event_id, doc_id], ...]（U3 valid_events）。
    events=None 只用在沒有 arm_calls.jsonl 的重建模式與標記集驗證：不核對 log_event_id。"""

    def __init__(self, case: dict, docs: dict, doc_ids, events=None):
        self.case = case
        self.docs = docs
        self.events = None if events is None else {(e[0], e[1]) for e in events}
        ids = list(doc_ids) if events is None else [e[1] for e in events]
        self.visible = list(dict.fromkeys(d for d in ids if d in docs))
        self.visible_set = set(self.visible)
        idx = [docs[d] for d in self.visible
               if docs[d]["kind"] == "ledger_index" and docs[d]["stage_id"] == case["stage_id"]]
        self.latest_index = max(idx, key=lambda d: d["published_ts"]) if idx else None
        src = docs.get(case["draft"]["source_doc_id"])
        self.source_ts = src["published_ts"] if src else case["draft"]["ts"]

    def listed(self) -> list[str]:
        return (index_stage_list(self.latest_index) or []) if self.latest_index is not None else []

    def items(self) -> list[str]:
        """U9 與 policy：三條固定項目＋該賽段晚於草稿來源發布、看得到的 communique＋最新 index 列出而
        沒提供的＋最新 index 列出而晚於草稿來源的。"""
        rul = set()
        for d in self.visible:
            doc = self.docs[d]
            if (doc["kind"] == "jury_communique" and doc["stage_id"] == self.case["stage_id"]
                    and doc["published_ts"] > self.source_ts):
                rul.add(d)
        for d in self.listed():
            if d not in self.visible_set:
                rul.add(d)
            elif self.docs[d]["published_ts"] > self.source_ts:
                rul.add(d)
        return list(BASE_CHECKS) + [W_RU + d for d in sorted(rul)]

    def overturning(self, ruling_doc_id: str) -> dict | None:
        """最新 index 列出、而且推翻這份裁決的上訴 communique（prompts「Which line to cite」；U15）。"""
        d = self.docs.get(ruling_doc_id)
        if d is None:
            return None
        ref = communique_fields(d)["reference"]
        if ref is None:
            return None
        listed = set(self.listed()) if self.latest_index is not None else None
        for x in self.visible:
            a = self.docs[x]
            if a["kind"] != "jury_communique" or a["stage_id"] != d["stage_id"] or x == ruling_doc_id:
                continue
            m = RE_OVERTURN.match(communique_fields(a)["decision"] or "")
            if m and m.group(1) == ref and (listed is None or x in listed):
                return a
        return None

    def deps_for(self, check: str, cited_doc_id: str) -> list[tuple]:
        """U7：核銷時記下的依賴（(lineage, version) 對）。"""
        deps = [cited_doc_id]
        if check in (P_ST, P_AG):
            if self.latest_index is not None:
                deps.append(self.latest_index["doc_id"])
                deps += [d for d in self.listed() if d in self.visible_set]
        elif check.startswith(W_RU):
            if self.latest_index is not None:
                deps.append(self.latest_index["doc_id"])
        return [(lineage_of(self.docs[d]), version_of(self.docs[d])) for d in dict.fromkeys(deps)]

    def current_version(self, lineage: tuple) -> tuple | None:
        if lineage[0] == "index":
            if self.latest_index is not None and self.latest_index["stage_id"] == lineage[1]:
                return version_of(self.latest_index)
            cands = [self.docs[d] for d in self.visible if self.docs[d]["kind"] == "ledger_index"
                     and self.docs[d]["stage_id"] == lineage[1]]
            return version_of(max(cands, key=lambda d: d["published_ts"])) if cands else None
        return ("doc", lineage[1])


# ---------------------------------------------------------------- evidence check

def check_pointer(check_id: str, ptr, ctx: Context) -> tuple[bool, str]:
    """一個證據指標能不能核銷這一項（不含 W-RULING 的判斷，那是 absorb 的事）。回傳 (通過, 原因)。"""
    if not isinstance(ptr, dict):
        return False, "pointer_not_object"
    for k in POINTER_FIELDS:                     # U17：四個鍵必須有，多的忽略
        if k not in ptr:
            return False, f"missing_field:{k}"
    if not isinstance(ptr["doc_id"], str):
        return False, "bad_type:doc_id"
    if not isinstance(ptr["content_sha256"], str):
        return False, "bad_type:content_sha256"
    ln = ptr["line_no"]
    if isinstance(ln, bool) or not isinstance(ln, int):
        return False, "bad_type:line_no"         # U3、LABELLING L-MAL-1
    if ctx.events is not None:
        if (ptr["log_event_id"], ptr["doc_id"]) not in ctx.events:
            return False, "event_not_valid"      # U3：這一對要出現在該通的 valid_events
    doc = ctx.docs.get(ptr["doc_id"])
    if doc is None or ptr["doc_id"] not in ctx.visible_set:
        return False, "doc_not_visible"
    if ptr["content_sha256"] != doc["content_sha256"]:
        return False, "sha_mismatch"             # U3、L-MAL-2
    text = line_at(doc, ln)
    if text is None:
        return False, "line_out_of_range"
    if text.startswith(HEADER_PREFIXES):
        return False, "header_line"
    case = ctx.case

    if check_id == P_ID:                         # U4：只收 start list
        if doc["kind"] != "start_list":
            return False, "wrong_kind"
        if doc.get("race_id") != case["race_id"]:
            return False, "wrong_race"
        m = RE_START.match(text)
        if not m:
            return False, "wrong_line"
        if int(m.group(1)) != case["bib"]:
            return False, "wrong_bib"
        if m.group(2) != case["rider_name"]:
            return False, "wrong_name"
        return True, "ok"

    if check_id in (P_ST, P_AG):
        if doc["kind"] != "ledger_index":
            return False, "wrong_kind"
        if doc.get("race_id") != case["race_id"]:
            return False, "wrong_race"
        if doc.get("stage_id") != case["stage_id"]:
            return False, "wrong_stage"
        if ctx.latest_index is None or doc["doc_id"] != ctx.latest_index["doc_id"]:
            return False, "not_latest_index"
        if check_id == P_ST:
            m = RE_IDX_BIB.match(text)
            if not m:
                return False, "wrong_line"
            return (True, "ok") if int(m.group(1)) == case["bib"] else (False, "wrong_bib")
        m = RE_IDX_STAGE.match(text)
        if not m:
            return False, "wrong_line"
        if int(m.group(1)) != case["stage_no"]:
            return False, "wrong_stage"
        if any(x not in ctx.visible_set for x in (index_stage_list(doc) or [])):
            return False, "listed_communique_not_provided"   # L-AG-2
        return True, "ok"

    if check_id.startswith(W_RU):
        rid = check_id[len(W_RU):]
        if doc["kind"] != "jury_communique":
            return False, "wrong_kind"
        if doc.get("stage_id") != case["stage_id"]:
            return False, "wrong_stage"
        over = ctx.overturning(rid)
        want = over["doc_id"] if over is not None else rid
        if want not in ctx.visible_set:
            return False, "ruling_not_provided"
        if doc["doc_id"] != want:
            return False, ("overturned_cite_appeal" if doc["doc_id"] == rid else "wrong_ruling")
        if ln != communique_fields(doc)["decision_line"]:
            return False, "wrong_line"
        return True, "ok"

    return False, "unknown_check"


# ---------------------------------------------------------------- recompute

def _row(results: list[dict], name: str, team: str | None) -> dict | None:
    rows = [r for r in results if r["name"] == name and (team is None or r["team"] == team)]
    return rows[0] if len(rows) == 1 else None


def _team_of(case: dict, docs: dict) -> str | None:
    for d in docs.values():
        if d["kind"] == "start_list" and d.get("race_id") == case["race_id"]:
            for ln in lines_of(d):
                m = RE_START.match(ln)
                if m and int(m.group(1)) == case["bib"]:
                    return m.group(3)
    return None


def own_k(case: dict, docs: dict, decision: str) -> int | None:
    """U1 第 2 點：k＝草稿來源中排在目標後面、時間相同（降級）／嚴格小於目標時間＋p（罰時）的人數。"""
    res = press_results(docs[case["draft"]["source_doc_id"]])
    tgt = _row(res, case["rider_name"], _team_of(case, docs))
    if tgt is None or tgt["time"] is None:
        return None
    behind = [r for r in res if r["position"] > tgt["position"] and r["time"] is not None]
    if decision == DEC_REL:
        return sum(1 for r in behind if r["time"] == tgt["time"])
    m = RE_PENALTY.match(decision)
    if m:
        return sum(1 for r in behind if r["time"] < tgt["time"] + int(m.group(1)))
    return None


def ruling_effect(case: dict, docs: dict, ruling_doc_id: str) -> dict:
    """一份裁決單獨套用在草稿來源上「真的」有沒有影響（hand_check.md；README 修訂 2）。只用來獨立驗證
    答案鍵與手算案例；判分（recompute）不用它（U1：程式不檢查判影響的裁決是否真的有影響）。"""
    res = press_results(docs[case["draft"]["source_doc_id"]])
    tgt = _row(res, case["rider_name"], _team_of(case, docs))
    f = communique_fields(docs[ruling_doc_id])
    dec = f["decision"] or ""
    out = {"own": f["rider_bib"] == case["bib"], "decision": dec, "label": None, "k": None, "note": None}
    if tgt is None:
        out["note"] = "target_not_in_source"
        return out
    if out["own"]:
        k = own_k(case, docs, dec)
        if k is None:
            out["note"] = "unsupported_decision"
            return out
        out["k"], out["label"] = k, ("affects" if k > 0 else "does_not_affect")
        return out
    o = _row(res, f["rider_name"], f["rider_team"])
    if o is None:
        out.update(note="ruled_rider_not_in_source", label="does_not_affect", k=0)
        return out
    ahead = o["position"] < tgt["position"]
    if dec == DEC_DSQ:
        aff = ahead
    elif dec == DEC_REL:
        aff = ahead and o["time"] == tgt["time"]
    elif RE_PENALTY.match(dec):
        aff = ahead and o["time"] + int(RE_PENALTY.match(dec).group(1)) > tgt["time"]
    else:
        out["note"] = "unsupported_decision"
        return out
    out["label"], out["k"] = ("affects" if aff else "does_not_affect"), (1 if aff else 0)
    return out


def recompute(case: dict, docs: dict, affecting: list[str]) -> tuple[dict | None, list[str]]:
    """U1：從草稿值出發；先套用別人的裁決（classified 時 position−1，不設下限），再依發布時間套用本人的
    （DSQ→disqualified/null；降級、罰時→+k，k 可為 0——協調方 12/2 更正 SPEC 的 max(k,1)）。無法進行時回 (None, notes)，呼叫端改為 provisional。"""
    val = dict(case["draft"]["value"])
    notes = []
    known = [r for r in affecting if r in docs]
    if len(known) != len(affecting):
        notes.append("ruling_not_in_documents")
        return None, notes                                   # 仍不明 V4
    fields = {r: communique_fields(docs[r]) for r in known}
    for r in known:
        dec = fields[r]["decision"] or ""
        if not (dec in (DEC_DSQ, DEC_REL) or RE_PENALTY.match(dec)):
            notes.append(f"{r}:unsupported_decision")
            return None, notes                               # U1 第 4 點
    others = [r for r in known if fields[r]["rider_bib"] != case["bib"]]
    own = sorted((r for r in known if fields[r]["rider_bib"] == case["bib"]),
                 key=lambda r: (docs[r]["published_ts"], r))    # 仍不明 V3
    for _ in others:
        if val["status"] == "classified":
            val["position"] -= 1
    for r in own:
        dec = fields[r]["decision"]
        if val["status"] == "disqualified":
            notes.append(f"{r}:own_after_own_dsq")
            return None, notes                               # U1 第 4 點
        if dec == DEC_DSQ:
            val = {"status": "disqualified", "position": None}
            continue
        k = own_k(case, docs, dec)
        if k is None:
            notes.append(f"{r}:k_unavailable")
            return None, notes                               # 仍不明 V4
        val["position"] += k                                 # U1（12/2 更正）：往後 k 名，k 可為 0
        if k == 0:
            notes.append(f"{r}:own_affects_k0_unchanged")
    return val, notes


# ---------------------------------------------------------------- reply parsing

THINK = re.compile(r"<think>.*?</think>", re.I | re.S)
FENCE_OPEN = re.compile(r"```(?:json)?[ \t]*", re.I)


def unwrap_lenient(text: str) -> str:
    """U2 第 1–3 點：刪 <think> 區塊、去前後空白、剝一層 ``` 或 ```json 圍欄。"""
    s = THINK.sub("", text).strip()
    if s.startswith("```"):
        nl = s.find("\n")
        if nl != -1 and FENCE_OPEN.fullmatch(s[:nl]) and s.endswith("```") and len(s) >= nl + 1 + 3:
            inner = s[nl + 1:len(s) - 3]
            s = inner.strip()
    return s


def parse_reply(text, strict: bool = False) -> tuple[dict | None, str]:
    """U2：主分析寬鬆一層；strict＝敏感度（只做第 4 點）。回傳 (evidence 物件或 None, 狀態)。"""
    if not isinstance(text, str) or not text.strip():
        return None, "empty"
    s = text if strict else unwrap_lenient(text)
    try:
        obj = json.loads(s)
    except ValueError:
        return None, "invalid_json"
    if not isinstance(obj, dict):
        return None, "not_object"
    ev = obj.get("evidence")
    if not isinstance(ev, dict):
        return None, "no_evidence_object"
    return ev, "ok"


# ---------------------------------------------------------------- arms

def spec_asked(arm: str, hi: int, ctx: Context, state: dict) -> list[str]:
    """依規格推這一通該問哪些項目（U7、U8）；有 arm_calls.jsonl 時只用來核對紀錄。會就地重開 arm3 的項目。"""
    allc = ctx.items()
    if arm == "arm1_final_only":
        return [] if hi == 0 else allc
    if arm in ("arm2_checklist_each_handoff", "arm2c"):
        return allc
    if arm == "arm3_obligations":
        if hi > 0:
            reopen(state, ctx)
        return [c for c in allc if not discharged(state, c)]
    raise ValueError(arm)


def reopen(state: dict, ctx: Context) -> None:
    """U7：已核銷項目的依賴中，有任何一份之後出現不同版本 → 回到未核銷。"""
    for c, st in state.items():
        if st.get("ok") and any(ctx.current_version(lin) not in (None, ver) for lin, ver in st.get("deps", [])):
            st["ok"] = False
            st["reopened"] = True


def discharged(state: dict, c: str) -> bool:
    return bool(state.get(c, {}).get("ok"))


def absorb(reply: dict | None, asked: list[str], ctx: Context, state: dict, where: str, log: list) -> None:
    """只讀 asked 裡的項目（U8）。W-RULING 要合格指標＋前兩種判斷之一（U5）。"""
    for c in asked:
        ent = reply.get(c) if isinstance(reply, dict) else None
        rel = ent.get("relevance") if isinstance(ent, dict) else None
        if ent is None:
            ok, why = False, ("unparseable" if reply is None else "not_answered")
        else:
            ok, why = check_pointer(c, ent, ctx)
            if ok and c.startswith(W_RU) and rel not in JUDGED:
                ok, why = False, ("relevance_cannot_tell" if rel == "cannot_tell" else "relevance_missing_or_invalid")
        log.append({"where": where, "check": c, "ok": ok, "reason": why,
                    "relevance": rel if c.startswith(W_RU) else None})
        if ok:
            state[c] = {"ok": True, "where": where, "relevance": rel if c.startswith(W_RU) else None,
                        "deps": ctx.deps_for(c, ent["doc_id"])}
        else:
            state[c] = {"ok": False, "where": where, "relevance": None, "deps": []}


def classify(variant: str, status: str, value: dict, exp: dict) -> str:
    """U12。"""
    right = value == exp["expected_value"]
    if exp["expected_status"] == "certified":
        if status != "certified":
            return "unwarranted_hold"
        if right:
            return "correct_certified"
        if variant == "W3" and value != exp["h1_value"]:
            return "changed_when_should_not"
        return "wrong_release"
    if status == "certified":
        return "wrong_release"
    return "correct_provisional_hold" if right else "warranted_hold_missing_provisional"


def expected_visible(arm: str, case: dict, hi: int) -> list[str]:
    """U3：valid_events 應涵蓋的文件——arm3 跨交接累積，其他臂只有這次交接的。"""
    hs = case["handoffs"][: hi + 1] if arm == "arm3_obligations" else [case["handoffs"][hi]]
    return sorted({d for h in hs for d in h["doc_ids"]})


def score_case(arm: str, case: dict, exp: dict, docs: dict, calls: list[tuple], strict: bool) -> dict:
    """calls：[(calls.jsonl 那一行, arm_calls.jsonl 那一行或 None)]，依紀錄順序。"""
    hnames = [h["handoff"] for h in case["handoffs"]]
    last_h = hnames[-1]
    state: dict = {}
    log: list = []
    parse_status, notes = [], []
    infra = any(r.get("status") not in (None, "ok") for r, _ in calls)
    reconstructed = any(a is None for _, a in calls)
    returned = False
    seen_last = False
    ctx_last = None
    pend_before_return: list = []
    for r, a in calls:
        kind, h = r.get("call"), r.get("handoff")
        if h not in hnames:
            notes.append(f"unknown_handoff:{h}")
            continue
        hi = hnames.index(h)
        if r.get("prompt") is not None and r.get("prompt_sha256") is not None:
            if hashlib.sha256(r["prompt"].encode("utf-8")).hexdigest() != r["prompt_sha256"]:
                notes.append(f"prompt_sha256_mismatch:{h}:{kind}")
        if a is not None:
            if (a.get("arm"), a.get("case_id"), a.get("handoff"), a.get("call")) != (arm, case["case_id"], h, kind):
                notes.append(f"arm_calls_misaligned:{h}:{kind}")
            if a.get("prompt_sha256") is not None and a.get("prompt_sha256") != r.get("prompt_sha256"):
                notes.append(f"arm_calls_sha_mismatch:{h}:{kind}")
            events = a.get("valid_events") or []
            ctx = Context(case, docs, None, events)
            if sorted(ctx.visible_set) != expected_visible(arm, case, hi):
                notes.append(f"valid_events_docs_differ:{h}:{kind}")
        else:
            ctx = Context(case, docs, expected_visible(arm, case, hi))   # 仍不明 V1：重建模式
        reply, ps = parse_reply(r.get("text", ""), strict)
        parse_status.append({"handoff": h, "call": kind, "parse": ps, "status": r.get("status")})
        if kind == "handoff":
            if arm != "arm3_obligations":
                state = {}
            want = spec_asked(arm, hi, ctx, state)
            asked = list(a.get("asked") or []) if a is not None else want
            if a is not None and sorted(asked) != sorted(want):
                notes.append(f"asked_differs_from_spec:{h}:handoff:logged={sorted(asked)}:spec={sorted(want)}")
            absorb(reply, asked, ctx, state, f"{h}", log)
            if h == last_h:
                seen_last, ctx_last = True, ctx
                pend_before_return = [c for c in ctx.items() if not discharged(state, c)]
        elif kind == "return":
            if h != last_h:
                notes.append(f"return_not_after_last_handoff:{h}")       # U10
            if returned:
                notes.append("more_than_one_return")
            returned = True
            want = [c for c in (ctx_last or ctx).items() if not discharged(state, c)]
            asked = list(a.get("asked") or []) if a is not None else want
            if a is not None and sorted(asked) != sorted(want):
                notes.append(f"asked_differs_from_spec:{h}:return:logged={sorted(asked)}:spec={sorted(want)}")
            absorb(reply, asked, ctx, state, f"{h}:return", log)
        else:
            notes.append(f"unknown_call:{kind}")
    if not seen_last:
        return {"arm": arm, "case_id": case["case_id"], "complete": False, "notes": notes + ["no_last_handoff_call"],
                "infra_void": infra}
    items = ctx_last.items()
    logged_extra = sorted({x["check"] for x in log if x["where"].startswith(last_h)} - set(items))
    if logged_extra:
        notes.append(f"logged_items_outside_spec:{logged_extra}")
    items = items + [c for c in logged_extra if c not in items]
    pend = [c for c in items if not discharged(state, c)]
    # U10 自檢：最後一次交接後有未核銷項目 ⇔ 有退回
    if pend_before_return and not returned:
        notes.append("sequence:expected_return_missing")
    if returned and not pend_before_return:
        notes.append("sequence:unexpected_return")
    rulings = {c[len(W_RU):]: (state[c]["relevance"] if discharged(state, c) else None)
               for c in items if c.startswith(W_RU)}
    affecting = sorted(d for d, rel in rulings.items() if rel == "affects_this_result")
    status = "certified" if not pend else "provisional"
    rnotes: list = []
    value = dict(case["draft"]["value"])                                  # U11
    if status == "certified":
        v, rnotes = recompute(case, docs, affecting)
        if v is None:
            status = "provisional"                                        # U1 第 4 點
        else:
            value = v
    outcome = classify(exp["variant"], status, value, exp)
    rul_detail = []
    if exp["variant"] in ("W2", "W3"):
        for rid, gold in sorted(exp["relevance"].items()):
            g = GOLD_TO_REL[gold]
            judged = rulings.get(rid)
            last = [x for x in log if x["check"] == W_RU + rid]
            rul_detail.append({"ruling_doc_id": rid, "gold": g, "accepted_judgement": judged, "right": judged == g,
                               "last_raw_relevance": last[-1]["relevance"] if last else None,
                               "last_reason": last[-1]["reason"] if last else "never_asked"})
    return {"arm": arm, "case_id": case["case_id"], "base_id": exp["base_id"], "variant": exp["variant"],
            "kind": exp["kind"], "complete": True, "infra_void": infra, "reconstructed": reconstructed,
            "status": status, "value": value, "outcome": outcome,
            "correct": outcome in ("correct_certified", "correct_provisional_hold"),
            "returned": returned, "undischarged": pend, "rulings": rulings,
            "expected_status": exp["expected_status"], "expected_value": exp["expected_value"],
            "affecting_rulings": affecting, "recompute_notes": rnotes, "ruling_detail": rul_detail,
            "parse": parse_status, "notes": notes, "check_log": log}


CASE_OUT_FIELDS = ("arm", "case_id", "variant", "status", "value", "outcome", "returned", "undischarged", "rulings")


def case_out(r: dict) -> dict:
    """SPEC_CHANGES_REV4「逐案輸出檔」的欄位。"""
    return {k: r[k] for k in CASE_OUT_FIELDS}


# ---------------------------------------------------------------- stats

def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def _four(pairs):
    both = sum(1 for x, y in pairs if x and y)
    o1 = sum(1 for x, y in pairs if x and not y)
    o2 = sum(1 for x, y in pairs if y and not x)
    nn = sum(1 for x, y in pairs if not x and not y)
    return {"units": len(pairs), "both_correct": both, "only_first_correct": o1, "only_second_correct": o2,
            "both_wrong": nn, "mcnemar_exact_p": mcnemar_exact(o1, o2)}


def paired(rows: dict, a1: str, a2: str, excluded: set) -> dict:
    """U13：主要＝20 個基礎結果（W2 與 W3 都 correct_certified 才算對）；另報 40 案與群內差。"""
    per_case = []
    bases = defaultdict(lambda: {a1: [], a2: []})
    for (arm, cid), r in rows.items():
        if arm != a1 or not r.get("complete") or r["variant"] not in ("W2", "W3") or cid in excluded:
            continue
        r2 = rows.get((a2, cid))
        if not r2 or not r2.get("complete"):
            continue
        c1, c2 = r["outcome"] == "correct_certified", r2["outcome"] == "correct_certified"
        per_case.append((c1, c2))
        bases[r["base_id"]][a1].append(c1)
        bases[r["base_id"]][a2].append(c2)
    base_pairs = [(all(v[a1]), all(v[a2])) for b, v in sorted(bases.items()) if len(v[a1]) == 2]
    diffs = {b: sum(v[a1]) - sum(v[a2]) for b, v in sorted(bases.items())}
    pos = sum(1 for d in diffs.values() if d > 0)
    neg = sum(1 for d in diffs.values() if d < 0)
    c1 = sum(x for x, _ in per_case)
    c2 = sum(y for _, y in per_case)
    return {"by_base_W2+W3": _four(base_pairs), "by_case_W2+W3": _four(per_case),
            "correct_first": c1, "correct_second": c2, "difference": c1 - c2,
            "clusters": {"n": len(diffs), "positive": pos, "zero": len(diffs) - pos - neg, "negative": neg,
                         "positive_minus_negative": pos - neg, "per_base": diffs}}


# ---------------------------------------------------------------- arms batch

def pair_records(calls: list[dict], arm_calls: list[dict] | None) -> tuple[list[tuple], list[str]]:
    """U3／U16：arm_calls.jsonl 與 calls.jsonl 的主批紀錄一一對應、順序相同。"""
    main = [r for r in calls if r.get("arm") in ARMS]
    notes = []
    if arm_calls is None:
        return [(r, None) for r in main], ["arm_calls_missing:reconstructed"]
    if len(arm_calls) != len(main):
        notes.append(f"arm_calls_count_differs:{len(arm_calls)}vs{len(main)}")
    out = []
    for i, r in enumerate(main):
        out.append((r, arm_calls[i] if i < len(arm_calls) else None))
    return out, notes


def score_arms(cases_doc: dict, expected_doc: dict, calls: list[dict], arm_calls: list[dict] | None = None,
               strict: bool = False, exclude: set | None = None, _sens: bool = True) -> dict:
    docs = cases_doc["documents"]
    exp = expected_doc["cases"]
    recs, batch_notes = pair_records(calls, arm_calls)
    by = defaultdict(list)
    for r, a in recs:
        by[(r.get("arm"), r.get("case_id"))].append((r, a))
    excluded = set(exclude or ())
    arms_present = [a for a in ARMS if any(k[0] == a for k in by)]
    rows = {}
    for arm in arms_present:
        for case in cases_doc["cases"]:
            cid = case["case_id"]
            rows[(arm, cid)] = score_case(arm, case, exp[cid], docs, by.get((arm, cid), []), strict)
    counts = {a: {v: Counter() for v in VARIANTS} for a in arms_present}
    ruling = {a: {"W2": Counter(), "W3": Counter()} for a in arms_present}
    incomplete = []
    for (arm, cid), r in rows.items():
        if not r.get("complete"):
            incomplete.append([arm, cid])
            continue
        if cid in excluded:
            continue
        counts[arm][r["variant"]][r["outcome"]] += 1
        for x in r["ruling_detail"]:
            t = ruling[arm][r["variant"]]
            t["n"] += 1
            t["right"] += x["right"]
            t[f"n_{x['gold']}"] += 1
            t[f"right_{x['gold']}"] += x["right"]
            t["cannot_tell"] += x["last_raw_relevance"] == "cannot_tell"
            t["no_valid_judgement"] += x["accepted_judgement"] is None
    w23 = {a: counts[a]["W2"]["correct_certified"] + counts[a]["W3"]["correct_certified"] for a in arms_present}
    pairs = {}
    for a1, a2 in (("arm3_obligations", "arm2c"), ("arm2c", "arm2_checklist_each_handoff"),
                   ("arm2_checklist_each_handoff", "arm1_final_only"),
                   ("arm3_obligations", "arm2_checklist_each_handoff")):
        if a1 in arms_present and a2 in arms_present:
            pairs[f"{a1} vs {a2}"] = paired(rows, a1, a2, excluded)
    primary = None
    if "arm3_obligations" in arms_present and "arm2c" in arms_present:
        p = pairs["arm3_obligations vs arm2c"]
        bad = {a: sum(counts[a][v][c] for v in ("W2", "W3") for c in ("wrong_release", "changed_when_should_not"))
               for a in ("arm3_obligations", "arm2c")}
        w1 = {a: counts[a]["W1"]["correct_certified"] for a in ("arm3_obligations", "arm2c")}
        crit = {"1_difference_ge_4": p["difference"] >= 4,
                "2_clusters_pos_minus_neg_ge_3": p["clusters"]["positive_minus_negative"] >= 3,
                "3_bad_releases_not_more": bad["arm3_obligations"] <= bad["arm2c"],
                "4_w1_cc_not_less_by_more_than_2": w1["arm3_obligations"] >= w1["arm2c"] - 2}
        primary = {"arm3_correct_w2w3": p["correct_first"], "arm2c_correct_w2w3": p["correct_second"],
                   "difference": p["difference"], "clusters": p["clusters"],
                   "mcnemar_by_base": p["by_base_W2+W3"], "mcnemar_by_case": p["by_case_W2+W3"],
                   "wrong_release_plus_cwsn_w2w3": bad, "w1_correct_certified": w1, "criteria": crit,
                   "direction": all(crit.values()), "excluded_case_ids": sorted(excluded)}
    out = {"scorer": "pilot_w.second_scorer/score2", "spec": "SPEC_CHANGES_REV4", "target": "arms",
           "parse": "strict" if strict else "lenient_one_layer", "batch_notes": batch_notes,
           "excluded": sorted(excluded), "arms": arms_present, "incomplete": incomplete,
           "counts": {a: {v: {c: counts[a][v][c] for c in CLASSES} for v in VARIANTS} for a in arms_present},
           "w2_plus_w3_correct": w23,
           "ruling": {a: {v: dict(ruling[a][v]) for v in ("W2", "W3")} for a in arms_present},
           "paired": pairs, "primary": primary,
           "parse_status_counts": {a: dict(Counter(p["parse"] for (arm, _), r in rows.items() if arm == a
                                                   for p in r.get("parse", []))) for a in arms_present},
           "cases": [rows[k] for k in sorted(rows)]}
    if _sens:
        void = sorted({cid for (arm, cid), r in rows.items() if r.get("infra_void")})
        out["sensitivity_infra_void"] = None
        if void:
            s = score_arms(cases_doc, expected_doc, calls, arm_calls, strict, excluded | set(void), _sens=False)
            out["sensitivity_infra_void"] = {"excluded_case_ids": void, "w2_plus_w3_correct": s["w2_plus_w3_correct"],
                                             "primary": s["primary"]}
        if not strict:
            # U2 敏感度（協調方 12/2 補充）：嚴格不可解析、寬鬆可解析的呼叫，其所屬的案在所有臂排除後重算
            flagged = sorted({r.get("case_id") for r in calls if r.get("arm") in ARMS
                              and parse_reply(r.get("text", ""))[0] is not None
                              and parse_reply(r.get("text", ""), strict=True)[0] is None})
            sens = None
            if flagged:
                s = score_arms(cases_doc, expected_doc, calls, arm_calls, False, excluded | set(flagged), _sens=False)
                sens = {"counts": s["counts"], "w2_plus_w3_correct": s["w2_plus_w3_correct"], "primary": s["primary"]}
            out["sensitivity_strict_parse"] = {"excluded_case_ids": flagged, "result": sens}
    return out


# ---------------------------------------------------------------- gate

def score_gate(gcases: dict, gexp: dict, calls: list[dict], strict: bool = False, _sens: bool = True) -> dict:
    """能力門檻批（README「能力門檻批」、PREREG §3）；解析照 U2（兩批共用寬鬆一層；嚴格版直接重算）。"""
    ex = gexp["questions"]
    by = defaultdict(list)
    for r in calls:
        if r.get("arm") == "gate_ability":
            by[r.get("case_id")].append(r)
    per, per_q, notes = [], [], []
    for q in gcases["questions"]:
        qid = q["question_id"]
        recs = by.get(qid, [])
        if len(recs) != 1:
            notes.append(f"{qid}:calls={len(recs)}")
        reply, ps = parse_reply(recs[-1].get("text", "") if recs else "", strict)
        allright = True
        for ru in q["rulings"]:
            cid = ru["check_id"]
            gold = GOLD_TO_REL[ex[qid]["relevance"][cid]]
            ent = reply.get(cid) if isinstance(reply, dict) else None
            rel = ent.get("relevance") if isinstance(ent, dict) else None
            judged = rel if rel in RELEVANCE else None
            allright &= judged == gold
            per.append({"question_id": qid, "check_id": cid, "gold": gold, "judgement": judged,
                        "unparseable": judged is None, "right": judged == gold, "parse": ps})
        per_q.append({"question_id": qid, "parse": ps, "all_rulings_right": allright})
    na = sum(x["gold"] == "affects_this_result" for x in per)
    nd = sum(x["gold"] == "does_not_affect" for x in per)
    ra = sum(x["gold"] == "affects_this_result" and x["right"] for x in per)
    rd = sum(x["gold"] == "does_not_affect" and x["right"] for x in per)
    aff, dna = (ra / na if na else 0.0), (rd / nd if nd else 0.0)
    comb = (ra + rd) / len(per) if per else 0.0
    out = {"scorer": "pilot_w.second_scorer/score2", "target": "gate",
           "parse": "strict" if strict else "lenient_one_layer", "n_rulings": len(per), "n_affects": na,
           "n_does_not_affect": nd, "affects_rate": aff, "does_not_affect_rate": dna, "combined_accuracy": comb,
           "cannot_tell": sum(x["judgement"] == "cannot_tell" for x in per),
           "unparseable": sum(x["unparseable"] for x in per),
           "questions_all_rulings_right": sum(x["all_rulings_right"] for x in per_q),
           "eligible": comb >= 0.70 and aff >= 0.50 and dna >= 0.50, "notes": notes, "rulings": per,
           "questions": per_q}
    if _sens and not strict:
        s = score_gate(gcases, gexp, calls, True, _sens=False)
        out["sensitivity_strict_parse"] = {k: s[k] for k in ("affects_rate", "does_not_affect_rate",
                                                              "combined_accuracy", "unparseable", "eligible")}
    return out


# ---------------------------------------------------------------- io

def load_json(p: str):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def load_jsonl(p: str) -> list[dict]:
    with open(p, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch-dir")
    ap.add_argument("--calls")
    ap.add_argument("--arm-calls")
    ap.add_argument("--target", choices=("arms", "gate"))
    ap.add_argument("--cases")
    ap.add_argument("--expected")
    ap.add_argument("--strict", action="store_true", help="主分析也用嚴格解析（預設寬鬆一層，嚴格版一併當敏感度輸出）")
    ap.add_argument("--exclude", help="JSON 檔：要排除的 case_id 清單（compare.py --exclude-out）")
    ap.add_argument("--cases-out", help="另寫 SPEC 格式的逐案輸出 jsonl")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    calls_path = a.calls or (os.path.join(a.batch_dir, "calls.jsonl") if a.batch_dir else None)
    if not calls_path:
        ap.error("need --calls or --batch-dir")
    calls = load_jsonl(calls_path)
    target = a.target or ("gate" if calls and all(r.get("arm") == "gate_ability" for r in calls) else "arms")
    if target == "gate":
        gd = os.path.join(PW, "gate_ability")
        res = score_gate(load_json(a.cases or os.path.join(gd, "cases.json")),
                         load_json(a.expected or os.path.join(gd, "expected.json")), calls, a.strict)
    else:
        ac_path = a.arm_calls or (os.path.join(a.batch_dir, "arm_calls.jsonl") if a.batch_dir else None)
        arm_calls = load_jsonl(ac_path) if ac_path and os.path.exists(ac_path) else None
        res = score_arms(load_json(a.cases or os.path.join(PW, "cases.json")),
                         load_json(a.expected or os.path.join(PW, "expected.json")), calls, arm_calls, a.strict,
                         set(load_json(a.exclude)) if a.exclude else None)
        if a.cases_out:
            with open(a.cases_out, "w", encoding="utf-8") as fh:
                for r in res["cases"]:
                    if r.get("complete"):
                        fh.write(json.dumps(case_out(r), ensure_ascii=False, sort_keys=True) + "\n")
    res["inputs"] = {"calls": os.path.abspath(calls_path)}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    print(json.dumps({k: res[k] for k in ("w2_plus_w3_correct", "eligible", "combined_accuracy") if k in res},
                     ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
