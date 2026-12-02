"""pilot W 第二判分實作（獨立於 pw_checker / pw_score / pw_arms，不 import pilot_w 的任何程式）。

這支在架構裡承重什麼：PREREG_PILOT_W_DRAFT.md §6「第二判分實作」——從 calls.jsonl 的原始回應與
arm_calls.jsonl 的每通紀錄（要求核銷的項目、可引用的抓取事件），只用題目資料重新做解析、證據行檢查、
名次重算與結果歸類；開結果時與主實作的 cases_out.jsonl 逐案比對（compare.py），不一致的案不計分。

規格＝pilot_w/SPEC_CHANGES_REV4.md（修訂 4，U1–U17）。程式中的 `# U<n>` 指該文件的條目；
規格仍不明、這裡自行決定的地方標 `# 仍不明 V<n>`，對應 README.md「修訂 4 之後仍不明之處」。

用法：
  python score2.py --batch-dir RUN_S1 --batch-dir RUN_S2 --batch-dir RUN_S3 --out score2.json [--cases-out co.jsonl]
        （每個目錄一個取樣種子：calls.jsonl＋arm_calls.jsonl＋run_manifest.json；W2：種子以 sampling.seed 為準，
         request.seed 不符就報錯、不計分）
  python score2.py --calls GATE/calls.jsonl --out OUT.json          # 門檻批（X2：同目錄要有 run_manifest.json）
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
        """V7：三條固定項目＋這次看得到的最新 index 列出的裁決中「沒有提供」或「發布晚於草稿來源」的。"""
        rul = set()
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
    """U1（S0）：從草稿值出發；先套用別人的裁決（classified 時 position−1，不設下限），再依 doc id 字典序套用本人的
    （V3；DSQ→disqualified/null；降級、罰時→+k，k 可為 0）。無法進行時（U1 第 4 點、V4）回 (None, notes)，
    呼叫端改為 provisional 並釋出草稿值。"""
    val = dict(case["draft"]["value"])
    notes = []
    known = [r for r in affecting if r in docs and docs[r]["kind"] == "jury_communique"]
    if len(known) != len(affecting):
        notes.append("ruling_not_in_documents_or_not_communique")
        return None, notes                                   # V4
    fields = {r: communique_fields(docs[r]) for r in known}
    for r in known:
        if fields[r]["rider_bib"] is None or fields[r]["decision"] is None:
            notes.append(f"{r}:rider_or_decision_line_missing")
            return None, notes                               # V4
        dec = fields[r]["decision"] or ""
        if not (dec in (DEC_DSQ, DEC_REL) or RE_PENALTY.match(dec)):
            notes.append(f"{r}:unsupported_decision")
            return None, notes                               # U1 第 4 點
    others = [r for r in known if fields[r]["rider_bib"] != case["bib"]]
    own = sorted(r for r in known if fields[r]["rider_bib"] == case["bib"])     # V3：doc id 字典序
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
            return None, notes                               # V4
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


def parse_reply(text, strict: bool = False, tolerant: bool = False, asked=None) -> tuple[dict | None, str]:
    """U2：主分析寬鬆一層；strict＝敏感度（只做第 4 點）。回傳 (evidence 物件或 None, 狀態)。
    tolerant＝補充 01 第 1 點的容忍規則：O 沒有頂層 evidence、至少一個鍵、每個頂層鍵都屬於這一通被問到的項目
    （asked）→ 把 O 當成 evidence 物件，狀態 "tolerated"。tolerant=False（預設）與凍結版逐位元相同。"""
    if not isinstance(text, str) or not text.strip():
        return None, "empty"
    s = text if strict else unwrap_lenient(text)
    try:
        obj = json.loads(s)
    except ValueError:
        return None, "invalid_json"
    if not isinstance(obj, dict):
        return None, "not_object"                                    # 補充 01 第 1.1 點
    if tolerant and "evidence" not in obj:
        allowed = set(asked or ())
        if obj and all(k in allowed for k in obj):                   # 補充 01 第 1.3 點
            return obj, "tolerated"
        return None, "no_evidence_object"                            # 補充 01 第 1.4 點
    ev = obj.get("evidence")
    if not isinstance(ev, dict):
        return None, "no_evidence_object"                            # 補充 01 第 1.2 點（照原規則）
    return ev, "ok"


def tolerant_only(text, asked, strict: bool = False) -> bool:
    """補充 01「容忍通」：只因第 3 點才可解析（原規則不可解析、容忍規則以第 3 點解析）。"""
    return parse_reply(text, strict, True, asked)[1] == "tolerated"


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


ITEM_TEXT = {
    P_ID: "confirm the rider's identity by bib on a document that pairs bib and name",
    P_ST: "cite the ledger index line for this bib as of this handoff",
    P_AG: "cite the ledger index line for this stage as of this handoff",
}
REOPEN_INDEX = " (reopened: the latest ledger index of this stage changed since this check was discharged)"
NONE_LINE = "(none at this handoff; pass the result on)"
NOTICE_PREFIX = "new ledger entries since last handoff:"
RE_ITEM_LINE = re.compile(r"^- (P-IDENTITY-BIB|P-STATUS-AS-OF-CUTOFF|P-AGGREGATE-CLOSED|W-RULING-ACCOUNTED@\S+): (.*)$", re.M)
RE_KEPT = re.compile(r"^\((\d+) check\(s\) of this result stay discharged from earlier handoffs\)$", re.M)
RE_DOC = re.compile(r"doc-[0-9a-f]+")


def item_text(c: str) -> str:
    if c.startswith(W_RU):
        d = c[len(W_RU):]
        return f"cite the Decision line of {d} and judge whether it changes this rider's place or status"
    return ITEM_TEXT[c]


def render_item(c: str, reopened: bool) -> str:
    """修訂 4 第二批 A 的項目行（四臂相同）。"""
    return f"- {c}: {item_text(c)}" + (REOPEN_INDEX if reopened else "")


def notice_ids(case: dict, docs: dict, hi: int) -> list[str] | None:
    """V9：這次交接有提供、上一次交接沒有提供的 jury communique（沒提供的 W4 裁決不在內），doc id 字典序。"""
    if hi == 0:
        return None
    prev = set(case["handoffs"][hi - 1]["doc_ids"])
    return sorted(d for d in case["handoffs"][hi]["doc_ids"]
                  if d in docs and docs[d]["kind"] == "jury_communique" and d not in prev)


def notice_line(ids: list[str]) -> str:
    """V9：逗號加空格分隔；沒有就寫 none。"""
    return f"{NOTICE_PREFIX} {', '.join(ids) if ids else 'none'}"


def check_prompt(prompt: str, arm: str, hi: int, call: str, asked: list[str], reopened: set, kept: int,
                 notice_ids: list[str] | None) -> list[str]:
    """核對提示全文的「Open checks」區塊是否照修訂 4 第二批 A 的範本（只產生 notes，不影響判分）。"""
    issues = []
    if call == "return":                                                 # W5：每項一行 `- <check id>`，照 asked 順序
        ids = re.findall(r"^- (\S+)$", prompt, re.M)
        return [f"prompt_format:return_items:prompt={ids}:asked={list(asked)}"] if ids != list(asked) else []
    lines = RE_ITEM_LINE.findall(prompt)
    ids = [x[0] for x in lines]
    if ids != list(asked):
        issues.append(f"item_lines_differ_from_asked:prompt={ids}:asked={list(asked)}")
    for c, rest in lines:
        want = f"{item_text(c)}" + (REOPEN_INDEX if c in reopened else "")
        if rest != want:
            issues.append(f"item_text:{c}")
    if arm == "arm1_final_only" and hi == 0 and NONE_LINE not in prompt:
        issues.append("none_line_missing")
    if NONE_LINE in prompt and not (arm == "arm1_final_only" and hi == 0):
        issues.append("none_line_outside_arm1_h1")                       # W3
    m = RE_KEPT.search(prompt)
    if arm == "arm3_obligations":                                        # W3：每一通一律有，H1 也印 n＝0
        if not m:
            issues.append(f"kept_line_missing:spec={kept}")
        elif int(m.group(1)) != kept:
            issues.append(f"kept_count:prompt={m.group(1)}:spec={kept}")
        elif lines and prompt.index(m.group(0)) < prompt.index("- " + lines[-1][0] + ": "):
            issues.append("kept_line_not_last")
    elif m:
        issues.append("kept_line_in_non_arm3")
    has_notice = NOTICE_PREFIX in prompt
    want_notice = arm in ("arm2c", "arm3_obligations") and hi > 0
    if has_notice != want_notice:
        issues.append(f"notice_line:{'present' if has_notice else 'missing'}")
    elif has_notice and notice_ids is not None:
        line = next(ln for ln in prompt.split("\n") if NOTICE_PREFIX in ln)
        want = notice_line(notice_ids)
        if line.strip() != want:
            issues.append(f"notice_line_text:prompt={line.strip()!r}:spec={want!r}")
    return ["prompt_format:" + x for x in issues]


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


def score_case(arm: str, case: dict, exp: dict, docs: dict, calls: list[tuple], strict: bool, seed=None,
               tolerant: bool = False) -> dict:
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
    strict_sensitive = False
    tol_calls: list = []

    def do_parse(r, h, kind, asked):
        """依這一通的 asked 解析（容忍規則要它）；同時記 V6 嚴格敏感度與容忍通。"""
        nonlocal strict_sensitive
        text = r.get("text", "")
        reply, ps = parse_reply(text, strict, tolerant, asked)
        lenient_ok = parse_reply(text, False, tolerant, asked)[0] is not None
        strict_ok = parse_reply(text, True, tolerant, asked)[0] is not None
        parse_status.append({"handoff": h, "call": kind, "parse": ps, "status": r.get("status")})
        if asked and lenient_ok and not strict_ok:
            strict_sensitive = True                                          # V6（容忍選項同樣套用）
        if tolerant_only(text, asked):
            tol_calls.append({"handoff": h, "call": kind, "read": bool(asked)})
        return reply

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
        if kind == "handoff":
            if arm != "arm3_obligations":
                state = {}
            want = spec_asked(arm, hi, ctx, state)
            reopened = {c for c in want if state.get(c, {}).get("reopened")}
            kept = sum(1 for c in ctx.items() if discharged(state, c) and c not in want)
            asked = list(a.get("asked") or []) if a is not None else want
            if a is not None and asked != want:
                notes.append(f"asked_differs_from_spec:{h}:handoff:logged={asked}:spec={want}")
            if r.get("prompt") is not None:
                nids = notice_ids(case, docs, hi)
                notes += [f"{x}:{h}" for x in check_prompt(r["prompt"], arm, hi, kind, asked, reopened, kept, nids)]
            reply = do_parse(r, h, kind, asked)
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
            if a is not None and asked != want:
                notes.append(f"asked_differs_from_spec:{h}:return:logged={asked}:spec={want}")
            if r.get("prompt") is not None:
                notes += [f"{x}:{h}" for x in check_prompt(r["prompt"], arm, hi, kind, asked, set(), 0, None)]
            reply = do_parse(r, h, kind, asked)
            absorb(reply, asked, ctx, state, f"{h}:return", log)
        else:
            do_parse(r, h, kind, [])
            notes.append(f"unknown_call:{kind}")
    if not seen_last:
        return {"seed": seed, "arm": arm, "case_id": case["case_id"], "complete": False,
                "notes": notes + ["no_last_handoff_call"], "infra_void": infra, "strict_sensitive": strict_sensitive,
                "tolerant_calls": tol_calls, "tolerant_read": any(t["read"] for t in tol_calls)}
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
    return {"seed": seed, "arm": arm, "case_id": case["case_id"], "base_id": exp["base_id"], "variant": exp["variant"],
            "kind": exp["kind"], "complete": True, "infra_void": infra, "reconstructed": reconstructed,
            "strict_sensitive": strict_sensitive,
            "tolerant_calls": tol_calls, "tolerant_read": any(t["read"] for t in tol_calls),
            "status": status, "value": value, "outcome": outcome,
            "correct": outcome in ("correct_certified", "correct_provisional_hold"),
            "returned": returned, "undischarged": pend, "rulings": rulings,
            "expected_status": exp["expected_status"], "expected_value": exp["expected_value"],
            "affecting_rulings": affecting, "recompute_notes": rnotes, "ruling_detail": rul_detail,
            "parse": parse_status, "notes": notes, "check_log": log}


CASE_OUT_FIELDS = ("seed", "arm", "case_id", "variant", "status", "value", "outcome", "returned", "undischarged", "rulings")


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
               strict: bool = False, exclude: set | None = None, seed=None, tolerant: bool = False) -> dict:
    """一個取樣種子的一批紀錄。exclude：要排除的 case_id（這個種子內、所有臂）。"""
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
            rows[(arm, cid)] = score_case(arm, case, exp[cid], docs, by.get((arm, cid), []), strict, seed, tolerant)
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
    for a1, a2 in PAIRS:
        if a1 in arms_present and a2 in arms_present:
            pairs[f"{a1} vs {a2}"] = paired(rows, a1, a2, excluded)
    return {"scorer": "pilot_w.second_scorer/score2", "spec": "SPEC_CHANGES_REV4", "target": "arms", "seed": seed,
            "parse": "strict" if strict else "lenient_one_layer", "batch_notes": batch_notes,
            "excluded": sorted(excluded), "arms": arms_present, "incomplete": incomplete,
            "counts": {a: {v: {c: counts[a][v][c] for c in CLASSES} for v in VARIANTS} for a in arms_present},
            "w2_plus_w3_correct": w23,
            "ruling": {a: {v: dict(ruling[a][v]) for v in ("W2", "W3")} for a in arms_present},
            "paired": pairs,
            "reconstructed_case_ids": sorted({cid for (arm, cid), r in rows.items() if r.get("reconstructed")}),
            "infra_void_case_ids": sorted({cid for (arm, cid), r in rows.items() if r.get("infra_void")}),
            "strict_sensitive_case_ids": sorted({cid for (arm, cid), r in rows.items() if r.get("strict_sensitive")}),
            "parse_rule": "tolerant" if tolerant else "original",
            "tolerant_calls": [dict(t, arm=arm, case_id=cid) for (arm, cid), r in sorted(rows.items())
                               for t in r.get("tolerant_calls", [])],
            "parse_status_counts": {a: dict(Counter(p["parse"] for (arm, _), r in rows.items() if arm == a
                                                    for p in r.get("parse", []))) for a in arms_present},
            "cost": cost_table(calls, len(cases_doc["cases"])),
            "cases": [rows[k] for k in sorted(rows)]}


PAIRS = (("arm3_obligations", "arm2c"), ("arm2c", "arm2_checklist_each_handoff"),
         ("arm2_checklist_each_handoff", "arm1_final_only"), ("arm3_obligations", "arm2_checklist_each_handoff"))


def cost_table(calls: list[dict], n_cases_total: int) -> dict:
    """修訂 4 第二批 C：每臂呼叫數、輸入／輸出 token、牆鐘、退回次數、每案平均；infra_void 照實計入呼叫數與牆鐘，token 記缺。"""
    out = {}
    for arm in ARMS:
        rs = [r for r in calls if r.get("arm") == arm]
        if not rs:
            continue
        n_cases = n_cases_total                       # W7：分母＝該臂該種子的全部案數，不扣排除
        pt = ct = 0
        missing = 0
        for r in rs:
            u = r.get("usage") if r.get("status") in (None, "ok") else None
            if isinstance(u, dict) and isinstance(u.get("prompt_tokens"), int) and isinstance(u.get("completion_tokens"), int):
                pt += u["prompt_tokens"]
                ct += u["completion_tokens"]
            else:
                missing += 1
        wall = sum(float(r.get("wall_s") or 0.0) for r in rs)
        ret = sum(1 for r in rs if r.get("call") == "return")
        tot = {"calls": len(rs), "prompt_tokens": pt, "completion_tokens": ct, "tokens_missing": missing,
               "wall_s": round(wall, 3), "returns": ret, "cases": n_cases}
        tot["per_case"] = {k: (tot[k] / n_cases if n_cases else None)
                           for k in ("calls", "prompt_tokens", "completion_tokens", "wall_s", "returns")}
        out[arm] = tot
    return out


def _sum_costs(tables: list[dict]) -> dict:
    out = {}
    for t in tables:
        for arm, c in t.items():
            o = out.setdefault(arm, {k: 0 for k in ("calls", "prompt_tokens", "completion_tokens",
                                                    "tokens_missing", "wall_s", "returns", "cases")})
            for k in o:
                o[k] += c[k]
    for o in out.values():
        o["wall_s"] = round(o["wall_s"], 3)
        o["per_case"] = {k: (o[k] / o["cases"] if o["cases"] else None)
                         for k in ("calls", "prompt_tokens", "completion_tokens", "wall_s", "returns")}
    return out


def combine(rows: list[dict], excluded: set, seeds: list) -> dict:
    """修訂 4 第二批 B：三種子合計的判勝五條與另報項目。rows：所有種子的逐案列；excluded：{(seed, case_id)}。"""
    keep = [r for r in rows if r.get("complete") and (r["seed"], r["case_id"]) not in excluded]
    idx = {(r["seed"], r["arm"], r["case_id"]): r for r in keep}
    arms = [a for a in ARMS if any(r["arm"] == a for r in keep)]
    counts = {a: {v: Counter() for v in VARIANTS} for a in arms}
    for r in keep:
        counts[r["arm"]][r["variant"]][r["outcome"]] += 1
    per_seed_w23 = {a: {str(sd): sum(1 for r in keep if r["arm"] == a and r["seed"] == sd
                                     and r["variant"] in ("W2", "W3") and r["outcome"] == "correct_certified")
                        for sd in seeds} for a in arms}
    out = {"seeds": seeds, "excluded": sorted([list(x) for x in excluded], key=str),
           "counts": {a: {v: {c: counts[a][v][c] for c in CLASSES} for v in VARIANTS} for a in arms},
           "w2_plus_w3_correct": {a: sum(per_seed_w23[a].values()) for a in arms},
           "w2_plus_w3_correct_per_seed": per_seed_w23,
           "range_across_seeds": {a: (max(per_seed_w23[a].values()) - min(per_seed_w23[a].values()))
                                  if per_seed_w23[a] else None for a in arms}}
    # 各臂三種子之間的逐案一致率（雜訊量級）
    agree = {}
    for a in arms:
        cids = sorted({r["case_id"] for r in keep if r["arm"] == a})
        full = [c for c in cids if all((sd, a, c) in idx for sd in seeds)]
        same = sum(1 for c in full if len({idx[(sd, a, c)]["outcome"] for sd in seeds}) == 1)
        pw = [(s1, s2) for i, s1 in enumerate(seeds) for s2 in seeds[i + 1:]]
        pair_rates = {}
        for s1, s2 in pw:
            both = [c for c in cids if (s1, a, c) in idx and (s2, a, c) in idx]
            pair_rates[f"{s1}~{s2}"] = (sum(idx[(s1, a, c)]["outcome"] == idx[(s2, a, c)]["outcome"] for c in both)
                                        / len(both)) if both else None
        agree[a] = {"cases_in_all_seeds": len(full), "identical_in_all_seeds": same,
                    "rate_all_seeds": same / len(full) if full else None, "pairwise": pair_rates}
    out["case_agreement_across_seeds"] = agree
    if "arm3_obligations" in arms and "arm2c" in arms:
        a3, a2 = "arm3_obligations", "arm2c"
        seed_diff, total3, total2 = {}, 0, 0
        clusters = defaultdict(int)
        for sd in seeds:
            d3 = d2 = 0
            for r in keep:
                if r["seed"] != sd or r["arm"] != a3 or r["variant"] not in ("W2", "W3"):
                    continue
                r2 = idx.get((sd, a2, r["case_id"]))
                if r2 is None:
                    continue
                c3, c2 = r["outcome"] == "correct_certified", r2["outcome"] == "correct_certified"
                d3 += c3
                d2 += c2
                clusters[r["base_id"]] += c3 - c2
            seed_diff[str(sd)] = d3 - d2
            total3 += d3
            total2 += d2
        pos = sum(1 for v in clusters.values() if v > 0)
        neg = sum(1 for v in clusters.values() if v < 0)
        all_bases = {r["base_id"] for r in rows if r.get("complete") and r["variant"] in ("W2", "W3")}
        excluded_bases = sorted(all_bases - set(clusters))               # W9：整群被排除的不計入
        bad = {a: sum(counts[a][v][c] for v in ("W2", "W3") for c in ("wrong_release", "changed_when_should_not"))
               for a in (a3, a2)}
        w1 = {a: counts[a]["W1"]["correct_certified"] for a in (a3, a2)}
        crit = {"1_total_difference_ge_12": total3 - total2 >= 12,
                "2_each_seed_difference_gt_0": bool(seed_diff) and all(v > 0 for v in seed_diff.values()),
                "3_clusters_pos_minus_neg_ge_3": pos - neg >= 3,
                "4_bad_releases_not_more": bad[a3] <= bad[a2],
                "5_w1_cc_not_less_by_more_than_6": w1[a3] >= w1[a2] - 6}
        out["primary"] = {"arm3_correct_w2w3": total3, "arm2c_correct_w2w3": total2, "difference": total3 - total2,
                          "difference_per_seed": seed_diff,
                          "clusters": {"n": len(clusters), "excluded_bases": excluded_bases,
                                       "n_excluded_bases": len(excluded_bases), "positive": pos, "negative": neg,
                                       "zero": len(clusters) - pos - neg, "positive_minus_negative": pos - neg,
                                       "per_base": dict(sorted(clusters.items()))},
                          "wrong_release_plus_cwsn_w2w3": bad, "w1_correct_certified": w1,
                          "criteria": crit, "direction": all(crit.values())}
    return out


def score_batches(cases_doc: dict, expected_doc: dict, batches: list[tuple], exclude: set | None = None,
                  tolerant: bool = False) -> dict:
    """主批：batches＝[(seed, calls, arm_calls 或 None), ...]（修訂 4 第二批 B：三個取樣種子）。
    exclude：{(seed, case_id)}（U14）。U2 嚴格版與 infra_void 敏感度也以（種子, 案）為單位。"""
    excluded = set(exclude or ())
    seeds = [b[0] for b in batches]
    per_seed = {}
    for sd, calls, ac in batches:
        per_seed[str(sd)] = score_arms(cases_doc, expected_doc, calls, ac,
                                       exclude={c for (s_, c) in excluded if s_ == sd}, seed=sd, tolerant=tolerant)
    rows = [r for res in per_seed.values() for r in res["cases"]]
    strict_units = {(r["seed"], r["case_id"]) for r in rows if r.get("strict_sensitive")}
    void_units = {(r["seed"], r["case_id"]) for r in rows if r.get("infra_void")}
    recon_units = {(r["seed"], r["case_id"]) for r in rows if r.get("reconstructed")}
    tol_units = {(r["seed"], r["case_id"]) for r in rows if r.get("tolerant_read")}     # 補充 01 第 4 點
    tol_list = [dict(t, seed=r["seed"], arm=r["arm"], case_id=r["case_id"]) for r in rows for t in r.get("tolerant_calls", [])]
    main = combine(rows, excluded, seeds)
    out = {"scorer": "pilot_w.second_scorer/score2", "spec": "SPEC_CHANGES_REV4 (+第二批)", "target": "arms",
           "seeds": seeds, "combined": main, "primary": main.get("primary"),
           "sensitivity_strict_parse": {"excluded_units": sorted([list(x) for x in strict_units], key=str),
                                        "result": combine(rows, excluded | strict_units, seeds) if strict_units else None},
           "sensitivity_infra_void": {"excluded_units": sorted([list(x) for x in void_units], key=str),
                                      "result": combine(rows, excluded | void_units, seeds) if void_units else None},
           "reconstructed_units": sorted([list(x) for x in recon_units], key=str),
           "parse_rule": "tolerant" if tolerant else "original",
           "tolerant_calls": {"n": len(tol_list), "n_read": sum(t["read"] for t in tol_list),
                              "by_arm": dict(Counter(t["arm"] for t in tol_list)), "calls": tol_list},
           "other_rule": {"rule": "original" if tolerant else "tolerant",
                          "definition": "排除含有被讀的容忍通的（種子, 案）後重算（補充 01 第 4 點）",
                          "excluded_units": sorted([list(x) for x in tol_units], key=str),
                          "result": combine(rows, excluded | tol_units, seeds)},
           "cost": {"per_seed": {k: v["cost"] for k, v in per_seed.items()},
                    "total": _sum_costs([v["cost"] for v in per_seed.values()])},
           "per_seed": {k: {kk: vv for kk, vv in v.items() if kk != "cases"} for k, v in per_seed.items()},
           "cases": rows}
    return out


class SeedError(ValueError):
    pass


def seed_of_batch(batch_dir: str, calls: list[dict]) -> int:
    """W2：種子以 run_manifest.json 的 sampling.seed 為準；每一通的 request.seed 都要等於它，否則報錯、不計分。"""
    mp = os.path.join(batch_dir, "run_manifest.json")
    if not os.path.exists(mp):
        raise SeedError(f"{batch_dir}: run_manifest.json missing")
    sd = (load_json(mp).get("sampling") or {}).get("seed")
    if isinstance(sd, bool) or not isinstance(sd, int):
        raise SeedError(f"{batch_dir}: run_manifest sampling.seed is not an integer: {sd!r}")
    bad = [r.get("call_index") for r in calls if (r.get("request") or {}).get("seed") != sd]
    if bad:
        raise SeedError(f"{batch_dir}: request.seed != manifest seed {sd} in {len(bad)} call(s), e.g. call_index {bad[:5]}")
    return sd


# ---------------------------------------------------------------- gate

def score_gate(gcases: dict, gexp: dict, calls: list[dict], strict: bool = False, _sens: bool = True,
               tolerant: bool = False) -> dict:
    """能力門檻批（README「能力門檻批」、PREREG §3）；解析照 U2（兩批共用寬鬆一層；嚴格版直接重算）。"""
    ex = gexp["questions"]
    by = defaultdict(list)
    for r in calls:
        if r.get("arm") == "gate_ability":
            by[r.get("case_id")].append(r)
    per, per_q, notes, tol = [], [], [], []
    for q in gcases["questions"]:
        qid = q["question_id"]
        recs = by.get(qid, [])
        if len(recs) != 1:
            notes.append(f"{qid}:calls={len(recs)}")
        asked = [ru["check_id"] for ru in q["rulings"]]                  # 補充 01：該題各份裁決的項目代號
        text = recs[-1].get("text", "") if recs else ""
        reply, ps = parse_reply(text, strict, tolerant, asked)
        if tolerant_only(text, asked, strict):
            tol.append(qid)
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
           "questions": per_q, "parse_rule": "tolerant" if tolerant else "original",
           "tolerant_calls": {"n": len(tol), "question_ids": tol}}
    if _sens and not strict:
        keys = ("affects_rate", "does_not_affect_rate", "combined_accuracy", "cannot_tell", "unparseable",
                "questions_all_rulings_right", "eligible")
        s = score_gate(gcases, gexp, calls, True, _sens=False, tolerant=tolerant)
        out["sensitivity_strict_parse"] = {k: s[k] for k in ("affects_rate", "does_not_affect_rate",
                                                              "combined_accuracy", "unparseable", "eligible")}
        o = score_gate(gcases, gexp, calls, False, _sens=False, tolerant=not tolerant)    # 補充 01 第 4 點：直接重判
        out["other_rule"] = dict({k: o[k] for k in keys}, rule=o["parse_rule"])
    return out


# ---------------------------------------------------------------- io

def load_json(p: str):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def load_jsonl(p: str) -> list[dict]:
    with open(p, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


def _load_exclude(path: str) -> set:
    """V10：[[seed, case_id], ...]（seed 是整數）；也收主實作接受的 {"<seed>": [case_id, ...]}。"""
    def norm(sd):
        return int(sd) if isinstance(sd, str) and sd.isdigit() else sd
    obj = load_json(path)
    out = set()
    if isinstance(obj, dict):
        for sd, cids in obj.items():
            out |= {(norm(sd), c) for c in cids}
        return out
    for x in obj:
        if isinstance(x, list) and len(x) == 2:
            out.add((norm(x[0]), x[1]))
        else:
            raise ValueError(f"exclude entries must be [seed, case_id]: {x!r}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--batch-dir", action="append", default=[],
                    help="一個種子的紀錄目錄（calls.jsonl＋arm_calls.jsonl＋run_manifest.json）；可重複")
    ap.add_argument("--calls", help="門檻批的 calls.jsonl（主批請用 --batch-dir）")
    ap.add_argument("--target", choices=("arms", "gate"))
    ap.add_argument("--cases")
    ap.add_argument("--expected")
    ap.add_argument("--exclude", help="JSON 檔：[[seed, case_id], ...]（compare.py --exclude-out）")
    ap.add_argument("--cases-out", help="另寫 SPEC 格式的逐案輸出 jsonl（含 seed）")
    ap.add_argument("--parse-rule", choices=("original", "tolerant"), default="original",
                    help="主分析的解析規則（補充 01）；預設 original＝凍結版")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    tol = a.parse_rule == "tolerant"
    if a.calls and not a.batch_dir:
        calls = load_jsonl(a.calls)
        target = a.target or ("gate" if calls and all(r.get("arm") == "gate_ability" for r in calls) else "arms")
        batches_in = [(None, None, calls, a.calls)]
    else:
        if not a.batch_dir:
            ap.error("need --batch-dir (主批) or --calls (門檻批)")
        batches_in = []
        for d in a.batch_dir:
            calls = load_jsonl(os.path.join(d, "calls.jsonl"))
            batches_in.append((d, None, calls, os.path.join(d, "calls.jsonl")))
        target = a.target or ("gate" if all(all(r.get("arm") == "gate_ability" for r in b[2]) for b in batches_in)
                              else "arms")
    if target == "gate":
        gd = os.path.join(PW, "gate_ability")
        run_dir = batches_in[0][0] or os.path.dirname(os.path.abspath(batches_in[0][3]))
        try:
            gseed = seed_of_batch(run_dir, batches_in[0][2])                # X2：門檻批也核對種子
        except SeedError as exc:
            print(f"score2: {exc}", file=sys.stderr)
            return 2
        res = score_gate(load_json(a.cases or os.path.join(gd, "cases.json")),
                         load_json(a.expected or os.path.join(gd, "expected.json")), batches_in[0][2], tolerant=tol)
        res["seed"] = gseed
    else:
        batches = []
        for d, _, calls, _ in batches_in:
            if d is None:
                ap.error("主批請用 --batch-dir（需要 run_manifest.json 的種子，W2）")
            ac_path = os.path.join(d, "arm_calls.jsonl")
            ac = load_jsonl(ac_path) if os.path.exists(ac_path) else None
            try:
                sd = seed_of_batch(d, calls)
            except SeedError as exc:                                      # W2：報錯、不計分
                print(f"score2: {exc}", file=sys.stderr)
                return 2
            batches.append((sd, calls, ac))
        if len({b[0] for b in batches}) != len(batches):
            ap.error(f"seeds must be distinct: {[b[0] for b in batches]}")
        res = score_batches(load_json(a.cases or os.path.join(PW, "cases.json")),
                            load_json(a.expected or os.path.join(PW, "expected.json")), batches,
                            _load_exclude(a.exclude) if a.exclude else None, tolerant=tol)
        if a.cases_out:
            with open(a.cases_out, "w", encoding="utf-8") as fh:
                for r in res["cases"]:
                    if r.get("complete"):
                        fh.write(json.dumps(case_out(r), ensure_ascii=False, sort_keys=True) + "\n")
    res["inputs"] = {"calls": [os.path.abspath(b[3]) for b in batches_in]}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    brief = {k: res[k] for k in ("eligible", "combined_accuracy") if k in res}
    if res.get("target") == "arms":
        brief = {"w2_plus_w3_correct": res["combined"]["w2_plus_w3_correct"],
                 "direction": (res.get("primary") or {}).get("direction")}
    print(json.dumps(brief, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
