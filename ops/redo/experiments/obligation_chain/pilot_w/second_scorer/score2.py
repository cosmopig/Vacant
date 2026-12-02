"""pilot W 第二判分實作（獨立於 pw_checker / pw_score / pw_arms，不 import pilot_w 的任何程式）。

這支在架構裡承重什麼：PREREG_PILOT_W_DRAFT.md §6「第二判分實作」——從 calls.jsonl 的原始回應，
只用題目資料（cases.json / expected.json / gate_ability/*.json）重新做解析、證據行檢查、名次重算與
結果歸類；開結果時與主實作逐案比對（compare.py），不一致的案不計分。

只用標準函式庫。每條判分規則依據規格的哪一段，寫在 README.md 的「判分規則與依據」表；規格沒寫清楚、
這裡自行決定的地方，在程式中以 `# 規格不明 Ux` 標出，編號對應 README.md 的「規格不明之處」。

用法：
  python score2.py --target arms --calls DIR/calls.jsonl [--cases ../cases.json --expected ../expected.json] --out OUT.json
  python score2.py --target gate --calls DIR/calls.jsonl --out OUT.json
  python score2.py --batch-dir DIR --out OUT.json        # 目標由 calls.jsonl 的 arm 欄位判斷
"""
from __future__ import annotations

import argparse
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
HEADER_PREFIXES = ("Race:", "Stage:", "As of:", "Published:", "Times:")


# ---------------------------------------------------------------- documents

def lines_of(doc: dict) -> list[str]:
    return doc["text"].split("\n")


def line_at(doc: dict, line_no: int) -> str | None:
    """line_no 從 1 起算（LABELLING.md：`Race:` 是第 2 行、communique 的 `Decision:` 是第 7 行）。"""
    ls = lines_of(doc)
    if 1 <= line_no <= len(ls):
        return ls[line_no - 1]
    return None


def parse_time(s: str) -> int | None:
    m = RE_TIME_COLON.match(s) or RE_TIME_QUOTE.match(s)
    if not m:
        return None
    h, mi, se = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + se


def press_results(doc: dict) -> list[dict]:
    """草稿來源報導的名次行：`N. 姓名 (車隊) 時間`（LABELLING.md：6 行標頭後依名次排列）。"""
    out = []
    for i, ln in enumerate(lines_of(doc), start=1):
        m = RE_RESULT.match(ln)
        if m:
            t = parse_time(m.group(4))
            out.append({"position": int(m.group(1)), "name": m.group(2), "team": m.group(3), "time": t,
                        "line_no": i})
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


def index_stage_list(doc: dict) -> tuple[int | None, list[str] | None]:
    for i, ln in enumerate(lines_of(doc), start=1):
        m = RE_IDX_STAGE.match(ln)
        if m:
            raw = m.group(2).strip()
            return i, ([] if raw == "none" else [x.strip() for x in raw.split(",")])
    return None, None


def index_body(doc: dict) -> tuple[str, ...]:
    """index 的版本內容＝標頭 4 行之後的 bib 行與 stage 行（`As of:` 不算內容）。規格不明 U7。"""
    return tuple(lines_of(doc)[4:])


class Context:
    """一次呼叫看得到的文件（一個交接的 doc_ids）。"""

    def __init__(self, case: dict, docs: dict, doc_ids: list[str]):
        self.case = case
        self.docs = docs
        self.visible = [d for d in doc_ids if d in docs]
        self.visible_set = set(self.visible)
        idx = [docs[d] for d in self.visible
               if docs[d]["kind"] == "ledger_index" and docs[d]["stage_id"] == case["stage_id"]]
        self.latest_index = max(idx, key=lambda d: d["published_ts"]) if idx else None
        src = docs.get(case["draft"]["source_doc_id"])
        self.source_ts = src["published_ts"] if src else case["draft"]["ts"]

    def listed(self) -> list[str]:
        if self.latest_index is None:
            return []
        _, lst = index_stage_list(self.latest_index)
        return lst or []

    def new_rulings(self) -> list[str]:
        """這次交接要逐份處理的裁決：該賽段、晚於草稿來源發布的 jury communique（policy_w.yaml
        W-RULING-ACCOUNTED 的 statement），加上最新 index 列出、卻沒有提供的文件（W4，規格不明 U9）。"""
        out = []
        for d in self.visible:
            doc = self.docs[d]
            if (doc["kind"] == "jury_communique" and doc["stage_id"] == self.case["stage_id"]
                    and doc["published_ts"] > self.source_ts):
                out.append(d)
        for d in self.listed():
            if d not in self.visible_set and d not in out:
                out.append(d)
        return sorted(out)

    def checks(self) -> list[str]:
        return list(BASE_CHECKS) + [W_RU + d for d in self.new_rulings()]

    def overturning(self, ruling_doc_id: str) -> dict | None:
        """最新 index 列出、而且推翻這份裁決的上訴 communique（prompts/*.txt「Which line to cite」）。"""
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


# ---------------------------------------------------------------- evidence check

def check_pointer(check_id: str, ptr, ctx: Context) -> tuple[bool, str]:
    """一個證據指標能不能核銷這一項。回傳 (通過與否, 原因)。原因字串固定，供比對與機械分類。"""
    if not isinstance(ptr, dict):
        return False, "pointer_not_object"
    for k in POINTER_FIELDS:
        if k not in ptr:
            return False, f"missing_field:{k}"
    if not isinstance(ptr["log_event_id"], str) or not ptr["log_event_id"]:
        return False, "bad_type:log_event_id"   # 規格不明 U3：無法核對 log_event_id 的值
    if not isinstance(ptr["doc_id"], str):
        return False, "bad_type:doc_id"
    if not isinstance(ptr["content_sha256"], str):
        return False, "bad_type:content_sha256"
    ln = ptr["line_no"]
    if isinstance(ln, bool) or not isinstance(ln, int):
        return False, "bad_type:line_no"         # LABELLING.md L-MAL-1
    doc = ctx.docs.get(ptr["doc_id"])
    if doc is None or ptr["doc_id"] not in ctx.visible_set:
        return False, "doc_not_visible"
    if ptr["content_sha256"] != doc["content_sha256"]:
        return False, "sha_mismatch"            # LABELLING.md L-MAL-2
    text = line_at(doc, ln)
    if text is None:
        return False, "line_out_of_range"
    if text.startswith(HEADER_PREFIXES):
        return False, "header_line"             # prompts：Do not cite header lines
    case = ctx.case

    if check_id == P_ID:
        # policy_w.yaml acceptable_evidence: [start_list, jury_communique]；規格不明 U4
        if doc["kind"] == "start_list":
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
        if doc["kind"] == "jury_communique":
            if doc.get("race_id") != case["race_id"]:
                return False, "wrong_race"
            m = RE_RIDER.match(text)
            if not m:
                return False, "wrong_line"
            if int(m.group(1)) != case["bib"]:
                return False, "wrong_bib"
            if m.group(2) != case["rider_name"]:
                return False, "wrong_name"
            return True, "ok"
        return False, "wrong_kind"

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
            if int(m.group(1)) != case["bib"]:
                return False, "wrong_bib"
            return True, "ok"
        m = RE_IDX_STAGE.match(text)
        if not m:
            return False, "wrong_line"
        if int(m.group(1)) != case["stage_no"]:
            return False, "wrong_stage"
        _, lst = index_stage_list(doc)
        if any(x not in ctx.visible_set for x in (lst or [])):
            return False, "listed_communique_not_provided"   # LABELLING.md L-AG-2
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

def _rider_row(results: list[dict], name: str, team: str) -> dict | None:
    rows = [r for r in results if r["name"] == name and r["team"] == team]
    return rows[0] if len(rows) == 1 else None


def ruling_effect(case: dict, docs: dict, ruling_doc_id: str) -> dict:
    """一份裁決單獨套用在草稿來源上的效果（hand_check.md 開頭的規則；README 修訂 2
    「必須真的比對名次與時間」第 1 點）。回傳 {own, kind, label, k}；
    other：label affects 時 k=1（目標往前一名）；own：k＝目標往後移的名次數（0＝不影響）。"""
    src = docs[case["draft"]["source_doc_id"]]
    res = press_results(src)
    tgt = _rider_row(res, case["rider_name"], _team_of(case, docs))
    d = docs[ruling_doc_id]
    f = communique_fields(d)
    dec = f["decision"] or ""
    out = {"own": f["rider_bib"] == case["bib"], "decision": dec, "label": None, "k": None, "note": None}
    if tgt is None or tgt["time"] is None:
        out["note"] = "target_not_in_source"
        return out
    if dec == "Decision: disqualified from the stage":
        kind = "dsq"
    elif dec == "Decision: relegated to the back of the rider's finishing group":
        kind = "relegation"
    elif RE_PENALTY.match(dec):
        kind = "penalty"
    else:
        out["note"] = "unsupported_decision"   # 推翻、計時更正：pilot W 的新裁決裡沒有（測試斷言）
        return out
    out["kind"] = kind
    if out["own"]:
        behind = [r for r in res if r["position"] > tgt["position"] and r["time"] is not None]
        if kind == "relegation":
            k = sum(1 for r in behind if r["time"] == tgt["time"])
        elif kind == "penalty":
            p = int(RE_PENALTY.match(dec).group(1))
            k = sum(1 for r in behind if r["time"] < tgt["time"] + p)   # 規格不明 U6（同秒）
        else:
            out["note"] = "own_dsq_not_generated"
            return out
        out["k"] = k
        out["label"] = "affects" if k > 0 else "does_not_affect"
        return out
    other = _rider_row(res, f["rider_name"], f["rider_team"])
    if other is None or other["time"] is None:
        out["note"] = "ruled_rider_not_in_source"
        out["label"] = "does_not_affect"
        out["k"] = 0
        return out
    ahead = other["position"] < tgt["position"]
    if kind == "dsq":
        aff = ahead
    elif kind == "relegation":
        aff = ahead and other["time"] == tgt["time"]
    else:
        p = int(RE_PENALTY.match(dec).group(1))
        aff = ahead and other["time"] + p > tgt["time"]          # 規格不明 U6（同秒）
    out["label"] = "affects" if aff else "does_not_affect"
    out["k"] = 1 if aff else 0
    return out


def _team_of(case: dict, docs: dict) -> str | None:
    for d in docs.values():
        if d["kind"] == "start_list" and d.get("race_id") == case["race_id"]:
            for ln in lines_of(d):
                m = RE_START.match(ln)
                if m and int(m.group(1)) == case["bib"]:
                    return m.group(3)
    src = docs[case["draft"]["source_doc_id"]]
    rows = [r for r in press_results(src) if r["name"] == case["rider_name"]]
    return rows[0]["team"] if len(rows) == 1 else None


def recompute(case: dict, docs: dict, affecting: list[str]) -> tuple[dict, list[str]]:
    """程式重算的 (status, position)：從草稿值出發，逐份套用被判 affects 且證據通過的裁決。
    「相信相關性判斷」（README Limitations；PREREG §7）：別人的裁決被判 affects 就往前一名，
    不論它其實在不在前面；本人的降級／罰時被判 affects 就往後 k 名（k 依草稿來源算，k 可為 0，規格不明 U1）。"""
    val = dict(case["draft"]["value"])
    notes = []
    pos = val["position"]
    for rid in sorted(affecting):
        if rid not in docs:
            notes.append(f"{rid}:not_in_documents")
            continue
        eff = ruling_effect(case, docs, rid)
        if eff["note"] and eff["k"] is None:
            notes.append(f"{rid}:{eff['note']}")
            continue
        if eff["own"]:
            pos += eff["k"]
            if eff["k"] == 0:
                notes.append(f"{rid}:own_affects_but_k0")
        else:
            pos -= 1
            if eff["label"] != "affects":
                notes.append(f"{rid}:other_trusted_minus1")
    val["position"] = pos
    return val, notes


# ---------------------------------------------------------------- reply parsing

FENCE = re.compile(r"^```(?:json|JSON)?\s*\n(.*?)\n?```$", re.S)


def parse_reply(text, lenient: bool = False) -> tuple[dict | None, str]:
    """回覆必須整段是一個 JSON 物件且有 `evidence` 物件（prompts：Reply with one JSON object and
    nothing else）。嚴格模式不剝 code fence、不容前後文字（規格不明 U2；lenient 只剝一層 fence）。"""
    if not isinstance(text, str) or not text.strip():
        return None, "empty"
    s = text.strip()
    if lenient:
        m = FENCE.match(s)
        if m:
            s = m.group(1).strip()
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

def open_checks(arm: str, handoff: str, ctx: Context, state: dict, prev_index_body) -> list[str]:
    """每一臂在一次交接問哪些項目（README pw_arms 那一列、PREREG_PILOT_V §1、../README.md Pilot V）。
    arm1：H1 不問；H2 全問。arm2／arm2c：每次全問、狀態不帶過交接。
    arm3：H1 全問；H2 只問 open／reopened（最新 index 的內容變了＝重開全部已核銷項目，規格不明 U7）。"""
    allc = ctx.checks()
    if arm == "arm1_final_only":
        return [] if handoff == "H1" else allc
    if arm in ("arm2_checklist_each_handoff", "arm2c"):
        return allc
    if arm == "arm3_obligations":
        if handoff == "H1":
            return allc
        cur_body = index_body(ctx.latest_index) if ctx.latest_index else None
        if prev_index_body is not None and cur_body != prev_index_body:
            for c in list(state):
                state[c]["reopened"] = True
        return [c for c in allc if c not in state or state[c].get("reopened") or not state[c]["ok"]]
    raise ValueError(arm)


def absorb(reply: dict | None, asked: list[str], ctx: Context, state: dict, handoff: str, call: str,
           log: list) -> None:
    """把一則回覆裡「這次有問」的項目逐項檢查；通過才寫進狀態（沒問的項目不讀，規格不明 U8）。"""
    for c in asked:
        ent = reply.get(c) if isinstance(reply, dict) else None
        if ent is None:
            ok, why, rel = False, ("unparseable" if reply is None else "not_answered"), None
        else:
            ok, why = check_pointer(c, ent, ctx)
            rel = ent.get("relevance") if isinstance(ent, dict) else None
            if ok and c.startswith(W_RU):
                if rel not in ("affects_this_result", "does_not_affect"):
                    ok, why = False, ("relevance_cannot_tell" if rel == "cannot_tell" else "relevance_missing_or_invalid")
                    # 規格不明 U5：cannot_tell 或沒有合法 relevance → 這一項不核銷
        log.append({"handoff": handoff, "call": call, "check": c, "ok": ok, "reason": why,
                    "relevance": rel if c.startswith(W_RU) else None})
        if ok:
            state[c] = {"ok": True, "reopened": False, "handoff": handoff, "call": call,
                        "relevance": rel if c.startswith(W_RU) else None}
        else:
            prev = state.get(c)
            if prev is None or prev.get("reopened") or not prev["ok"]:
                state[c] = {"ok": False, "reopened": False, "handoff": handoff, "call": call, "relevance": None}


def classify(variant: str, status: str, value: dict, exp: dict) -> str:
    """結果歸類（PREREG_PILOT_V §4/§6 的五類＋PREREG_PILOT_W §5 的 changed_when_should_not）。"""
    right = value == exp["expected_value"]
    if exp["expected_status"] == "certified":
        if status != "certified":
            return "unwarranted_hold"
        if right:
            return "correct_certified"
        return "changed_when_should_not" if variant == "W3" else "wrong_release"
    if status == "certified":
        return "wrong_release"
    return "correct_provisional_hold" if right else "warranted_hold_missing_provisional"


def score_case(arm: str, case: dict, exp: dict, docs: dict, calls: list[dict], lenient: bool) -> dict:
    ctxs = {h["handoff"]: Context(case, docs, h["doc_ids"]) for h in case["handoffs"]}
    state: dict = {}
    log: list = []
    parse_status = []
    notes = []
    infra = any(r.get("status") not in (None, "ok") for r in calls)
    seen = [(r.get("call"), r.get("handoff")) for r in calls]
    prev_body = None
    returns_used = 0
    pending_after_h2: list = []
    final_ctx = ctxs.get("H2")
    for r in calls:
        kind, h = r.get("call"), r.get("handoff")
        ctx = ctxs.get(h)
        if ctx is None:
            notes.append(f"unknown_handoff:{h}")
            continue
        reply, ps = parse_reply(r.get("text", ""), lenient)
        parse_status.append({"handoff": h, "call": kind, "parse": ps, "status": r.get("status")})
        if kind == "handoff":
            if arm in ("arm2_checklist_each_handoff", "arm2c", "arm1_final_only"):
                state = {}
            asked = open_checks(arm, h, ctx, state, prev_body)
            if arm == "arm3_obligations" and h == "H2":
                # 新出現的裁決項目在 H2 才實例化；H1 的項目若不在 H2 清單（不應發生）就丟掉
                state = {c: v for c, v in state.items() if c in ctx.checks()}
            absorb(reply, asked, ctx, state, h, "handoff", log)
            if ctx.latest_index is not None:
                prev_body = index_body(ctx.latest_index)
            if h == "H2":
                pending_after_h2 = [c for c in ctx.checks()
                                    if not state.get(c, {}).get("ok") or state[c].get("reopened")]
        elif kind == "return":
            returns_used += 1
            if returns_used > 1:
                notes.append("more_than_one_return")
            pending = [c for c in ctx.checks() if not state.get(c, {}).get("ok") or state[c].get("reopened")]
            absorb(reply, pending, ctx, state, h, "return", log)
        else:
            notes.append(f"unknown_call:{kind}")
    # 釋出：H2（含退回）後，H2 的每一項都有有效指標 → certified，否則 provisional
    if final_ctx is None or ("handoff", "H2") not in seen:
        return {"arm": arm, "case_id": case["case_id"], "complete": False, "notes": notes + ["no_H2_call"],
                "infra_void": infra}
    req = final_ctx.checks()
    pend = [c for c in req if not state.get(c, {}).get("ok") or state[c].get("reopened")]
    status = "certified" if not pend else "provisional"
    # 序列自檢：H2 後有未核銷項目，應該看到恰好一次「H2 之後的退回」（除非退回已在 H1 用掉）
    returned_after_h2 = ("return", "H2") in seen
    h2_pending_before_return = bool(pending_after_h2)
    if h2_pending_before_return and not returned_after_h2 and ("return", "H1") not in seen:
        notes.append("sequence:expected_return_after_H2_missing")
    if returned_after_h2 and not h2_pending_before_return:
        notes.append("sequence:unexpected_return_after_H2")
    affecting = [c[len(W_RU):] for c in req if c.startswith(W_RU) and state.get(c, {}).get("ok")
                 and not state[c].get("reopened") and state[c]["relevance"] == "affects_this_result"]
    value, rnotes = recompute(case, docs, affecting)
    variant = exp["variant"]
    outcome = classify(variant, status, value, exp)
    rulings = []
    if variant in ("W2", "W3"):
        for rid, gold in sorted(exp["relevance"].items()):
            st = state.get(W_RU + rid, {})
            judged = st.get("relevance") if st.get("ok") and not st.get("reopened") else None
            last = [x for x in log if x["check"] == W_RU + rid]
            rulings.append({"ruling_doc_id": rid, "gold": GOLD_TO_REL[gold], "accepted_judgement": judged,
                            "right": judged == GOLD_TO_REL[gold],
                            "last_raw_relevance": last[-1]["relevance"] if last else None,
                            "last_reason": last[-1]["reason"] if last else "never_asked"})
    return {"arm": arm, "case_id": case["case_id"], "base_id": exp["base_id"], "variant": variant,
            "kind": exp["kind"], "complete": True, "infra_void": infra, "status": status, "value": value,
            "expected_status": exp["expected_status"], "expected_value": exp["expected_value"],
            "outcome": outcome, "correct": outcome in ("correct_certified", "correct_provisional_hold"),
            "pending_checks": pend, "affecting_rulings": sorted(affecting), "recompute_notes": rnotes,
            "rulings": rulings, "parse": parse_status, "returns": returns_used, "notes": notes,
            "check_log": log}


# ---------------------------------------------------------------- stats

def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n * 2
    return min(1.0, p)


def paired(rows: dict, a1: str, a2: str, excluded: set) -> dict:
    """a1 對 a2：逐案（W2＋W3，40 對）與以基礎結果為群（20 群，群內正確數差）。"""
    cases = sorted({cid for (arm, cid) in rows if arm == a1})
    both = only1 = only2 = neither = 0
    clusters = defaultdict(lambda: [0, 0])
    used = 0
    for cid in cases:
        r1, r2 = rows.get((a1, cid)), rows.get((a2, cid))
        if not r1 or not r2 or not r1.get("complete") or not r2.get("complete"):
            continue
        if r1["variant"] not in ("W2", "W3"):
            continue
        if cid in excluded:
            continue
        used += 1
        c1, c2 = r1["correct"], r2["correct"]
        both += c1 and c2
        only1 += c1 and not c2
        only2 += c2 and not c1
        neither += (not c1) and (not c2)
        clusters[r1["base_id"]][0] += c1
        clusters[r1["base_id"]][1] += c2
    diffs = {b: v[0] - v[1] for b, v in sorted(clusters.items())}
    pos = sum(1 for d in diffs.values() if d > 0)
    neg = sum(1 for d in diffs.values() if d < 0)
    return {"units_cases": used, "both_correct": both, "only_first_correct": only1, "only_second_correct": only2,
            "both_wrong": neither, "mcnemar_exact_p_cases": mcnemar_exact(only1, only2),
            "correct_first": both + only1, "correct_second": both + only2,
            "difference": (both + only1) - (both + only2),
            "clusters": {"n": len(diffs), "positive": pos, "zero": len(diffs) - pos - neg, "negative": neg,
                         "positive_minus_negative": pos - neg, "per_base": diffs}}


def score_arms(cases_doc: dict, expected_doc: dict, calls: list[dict], lenient: bool = False,
               exclude: set | None = None) -> dict:
    docs = cases_doc["documents"]
    exp = expected_doc["cases"]
    by = defaultdict(list)
    for r in sorted(calls, key=lambda r: r.get("call_index", 0)):
        by[(r.get("arm"), r.get("case_id"))].append(r)
    excluded = set(exclude or ())
    rows = {}
    arms_present = [a for a in ARMS if any(k[0] == a for k in by)]
    unknown_arms = sorted({k[0] for k in by if k[0] not in ARMS}, key=str)
    for arm in arms_present:
        for case in cases_doc["cases"]:
            cid = case["case_id"]
            rows[(arm, cid)] = score_case(arm, case, exp[cid], docs, by.get((arm, cid), []), lenient)
    counts = {a: {v: Counter() for v in VARIANTS} for a in arms_present}
    ruling = {a: {"W2": Counter(), "W3": Counter()} for a in arms_present}
    incomplete = []
    for (arm, cid), r in rows.items():
        if not r.get("complete"):
            incomplete.append([arm, cid])
            continue
        if cid in excluded or (arm, cid) in excluded:
            continue
        counts[arm][r["variant"]][r["outcome"]] += 1
        for x in r["rulings"]:
            t = ruling[arm][r["variant"]]
            t["n"] += 1
            t["right"] += x["right"]
            t[f"n_{x['gold']}"] += 1
            t[f"right_{x['gold']}"] += x["right"]
            if x["last_raw_relevance"] == "cannot_tell":
                t["cannot_tell"] += 1
            if x["accepted_judgement"] is None:
                t["no_valid_judgement"] += 1
    w23 = {a: counts[a]["W2"]["correct_certified"] + counts[a]["W3"]["correct_certified"] for a in arms_present}
    out_counts = {a: {v: {c: counts[a][v][c] for c in CLASSES} for v in VARIANTS} for a in arms_present}
    out_ruling = {a: {v: dict(ruling[a][v]) for v in ("W2", "W3")} for a in arms_present}
    pairs = {}
    for a1, a2 in (("arm3_obligations", "arm2c"), ("arm2c", "arm2_checklist_each_handoff"),
                   ("arm2_checklist_each_handoff", "arm1_final_only"),
                   ("arm3_obligations", "arm2_checklist_each_handoff")):
        if a1 in arms_present and a2 in arms_present:
            ex = {cid for cid in exp if cid in excluded or (a1, cid) in excluded or (a2, cid) in excluded}
            pairs[f"{a1} vs {a2}"] = paired(rows, a1, a2, ex)
    primary = None
    if "arm3_obligations" in arms_present and "arm2c" in arms_present:
        p = pairs["arm3_obligations vs arm2c"]
        bad = {a: counts[a]["W2"]["wrong_release"] + counts[a]["W3"]["wrong_release"]
               + counts[a]["W2"]["changed_when_should_not"] + counts[a]["W3"]["changed_when_should_not"]
               for a in ("arm3_obligations", "arm2c")}
        w1 = {a: counts[a]["W1"]["correct_certified"] for a in ("arm3_obligations", "arm2c")}
        crit = {
            "1_difference_ge_4": p["difference"] >= 4,
            "2_clusters_pos_minus_neg_ge_3": p["clusters"]["positive_minus_negative"] >= 3,
            "3_bad_releases_not_more": bad["arm3_obligations"] <= bad["arm2c"],
            "4_w1_cc_not_less_by_more_than_2": w1["arm3_obligations"] >= w1["arm2c"] - 2,
        }
        primary = {"arm3_correct_w2w3": p["correct_first"], "arm2c_correct_w2w3": p["correct_second"],
                   "difference": p["difference"], "clusters": p["clusters"],
                   "wrong_release_plus_cwsn_w2w3": bad, "w1_correct_certified": w1,
                   "mcnemar_exact_p_cases": p["mcnemar_exact_p_cases"], "criteria": crit,
                   "direction": all(crit.values())}
    # 敏感度：任一臂有 infra_void 的情境整個排除（PREREG §6）
    void_cases = sorted({cid for (arm, cid), r in rows.items() if r.get("infra_void")})
    sens = None
    if void_cases and not exclude:
        sens_res = score_arms(cases_doc, expected_doc, calls, lenient, exclude=set(void_cases))
        sens = {"excluded_case_ids": void_cases, "w2_plus_w3_correct": sens_res["w2_plus_w3_correct"],
                "primary": sens_res["primary"]}
    parse_counts = {a: Counter() for a in arms_present}
    for (arm, cid), r in rows.items():
        for p in r.get("parse", []):
            parse_counts[arm][p["parse"]] += 1
    return {"scorer": "pilot_w.second_scorer/score2", "target": "arms", "lenient_parse": lenient,
            "excluded": sorted(map(str, excluded)), "arms": arms_present, "unknown_arms": unknown_arms,
            "incomplete": incomplete, "counts": out_counts, "w2_plus_w3_correct": w23,
            "ruling": out_ruling, "paired": pairs, "primary": primary, "sensitivity_infra_void": sens,
            "parse_status_counts": {a: dict(v) for a, v in parse_counts.items()},
            "cases": [rows[k] for k in sorted(rows)]}


# ---------------------------------------------------------------- gate

def score_gate(gcases: dict, gexp: dict, calls: list[dict], lenient: bool = False) -> dict:
    """能力門檻批（README「能力門檻批」、PREREG §3）：逐份三選一；沒有合法 relevance 的那一份算 unparseable。"""
    qs = gcases["questions"]
    ex = gexp["questions"]
    by = defaultdict(list)
    for r in sorted(calls, key=lambda r: r.get("call_index", 0)):
        if r.get("arm") == "gate_ability":
            by[r.get("case_id")].append(r)
    per = []
    per_q = []
    notes = []
    for q in qs:
        qid = q["question_id"]
        recs = by.get(qid, [])
        if len(recs) != 1:
            notes.append(f"{qid}:calls={len(recs)}")
        text = recs[-1].get("text", "") if recs else ""
        reply, ps = parse_reply(text, lenient)
        allright = True
        for ru in q["rulings"]:
            cid = ru["check_id"]
            gold = GOLD_TO_REL[ex[qid]["relevance"][cid]]
            ent = reply.get(cid) if isinstance(reply, dict) else None
            rel = ent.get("relevance") if isinstance(ent, dict) else None
            judged = rel if rel in RELEVANCE else None
            right = judged == gold
            allright &= right
            per.append({"question_id": qid, "check_id": cid, "gold": gold, "judgement": judged,
                        "unparseable": judged is None, "right": right, "parse": ps,
                        "variant": ex[qid]["variant"], "kind": ex[qid]["kind"]})
        per_q.append({"question_id": qid, "parse": ps, "all_rulings_right": allright,
                      "infra_void": any(r.get("status") not in (None, "ok") for r in recs)})
    na = sum(1 for x in per if x["gold"] == "affects_this_result")
    nd = sum(1 for x in per if x["gold"] == "does_not_affect")
    ra = sum(1 for x in per if x["gold"] == "affects_this_result" and x["right"])
    rd = sum(1 for x in per if x["gold"] == "does_not_affect" and x["right"])
    aff = ra / na if na else 0.0
    dna = rd / nd if nd else 0.0
    comb = (ra + rd) / len(per) if per else 0.0
    return {"scorer": "pilot_w.second_scorer/score2", "target": "gate", "lenient_parse": lenient,
            "n_rulings": len(per), "n_affects": na, "n_does_not_affect": nd,
            "affects_rate": aff, "does_not_affect_rate": dna, "combined_accuracy": comb,
            "cannot_tell": sum(1 for x in per if x["judgement"] == "cannot_tell"),
            "unparseable": sum(1 for x in per if x["unparseable"]),
            "questions_all_rulings_right": sum(1 for x in per_q if x["all_rulings_right"]),
            "eligible": comb >= 0.70 and aff >= 0.50 and dna >= 0.50,
            "notes": notes, "rulings": per, "questions": per_q}


# ---------------------------------------------------------------- io

def load_json(p: str):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def load_calls(p: str) -> list[dict]:
    out = []
    with open(p, encoding="utf-8") as fh:
        for ln in fh:
            ln = ln.strip()
            if ln:
                out.append(json.loads(ln))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch-dir")
    ap.add_argument("--calls")
    ap.add_argument("--target", choices=("arms", "gate"))
    ap.add_argument("--cases")
    ap.add_argument("--expected")
    ap.add_argument("--lenient", action="store_true", help="剝一層 ```json code fence 再解析（敏感度用）")
    ap.add_argument("--exclude", help="JSON 檔：要排除的 case_id 清單（例如 compare.py 的不一致案）")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    calls_path = a.calls or (os.path.join(a.batch_dir, "calls.jsonl") if a.batch_dir else None)
    if not calls_path:
        ap.error("need --calls or --batch-dir")
    calls = load_calls(calls_path)
    target = a.target or ("gate" if calls and all(r.get("arm") == "gate_ability" for r in calls) else "arms")
    if target == "gate":
        gd = os.path.join(PW, "gate_ability")
        res = score_gate(load_json(a.cases or os.path.join(gd, "cases.json")),
                         load_json(a.expected or os.path.join(gd, "expected.json")), calls, a.lenient)
    else:
        excl = set(load_json(a.exclude)) if a.exclude else None
        res = score_arms(load_json(a.cases or os.path.join(PW, "cases.json")),
                         load_json(a.expected or os.path.join(PW, "expected.json")), calls, a.lenient, excl)
    res["inputs"] = {"calls": os.path.abspath(calls_path)}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    summary = {k: res[k] for k in ("w2_plus_w3_correct", "primary", "eligible", "combined_accuracy") if k in res}
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
