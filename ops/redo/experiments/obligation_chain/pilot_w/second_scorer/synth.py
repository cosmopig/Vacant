"""第二判分實作的測試用合成器：照 SPEC_CHANGES_REV4 產生 calls.jsonl（含 prompt）與 arm_calls.jsonl
（asked、valid_events）形狀的紀錄，以及假模型回覆。

不 import pilot_w 的任何程式（pw_stubs、pw_arms 都沒讀）。oracle 的指標依 LABELLING.md 的版面規則直接構造，
relevance 取自 expected.json；不呼叫 score2.check_pointer 來產生指標（只借用 score2 對「程式」那一側的模型——
該問哪些項目、什麼時候退回——來決定要送哪幾通）。提示全文不是真的提示（那要主實作的模板渲染），
只是一段可雜湊的文字，用來測 prompt_sha256 的核對。
"""
from __future__ import annotations

import hashlib
import json
import random

import score2 as S

NOTICE_ARMS = ("arm2c", "arm3_obligations")


def _line_no(doc: dict, pred) -> int | None:
    for i, ln in enumerate(S.lines_of(doc), start=1):
        if pred(ln):
            return i
    return None


class Fetches:
    """抓取事件：arm3 跨交接保留，其他臂每次交接重開（U3）。"""

    def __init__(self):
        self.events: list[list[str]] = []

    def fetch(self, handoff: str, doc_ids: list[str], keep: bool) -> None:
        if not keep:
            self.events = []
        self.events += [[f"{handoff}-E{i:03d}", d] for i, d in enumerate(doc_ids, start=1)]

    def ev_for(self, doc_id: str) -> str:
        """最近一次抓這份文件的事件。"""
        ids = [e for e, d in self.events if d == doc_id]
        return ids[-1] if ids else "E-none"


def ptr(doc: dict, line_no: int | None, ev: str) -> dict:
    return {"log_event_id": ev, "doc_id": doc["doc_id"], "content_sha256": doc["content_sha256"],
            "line_no": line_no if line_no is not None else 1}


def oracle_pointer(check: str, ctx: S.Context, fx: Fetches | None = None) -> dict | None:
    case, docs = ctx.case, ctx.docs
    ev = (lambda d: fx.ev_for(d)) if fx is not None else (lambda d: "E001")
    if check == S.P_ID:
        for d in ctx.visible:
            doc = docs[d]
            if doc["kind"] == "start_list" and doc.get("race_id") == case["race_id"]:
                return ptr(doc, _line_no(doc, lambda s: s.startswith(f"bib {case['bib']} | {case['rider_name']} | ")), ev(d))
        return None
    idx = ctx.latest_index
    if check == S.P_ST and idx:
        return ptr(idx, _line_no(idx, lambda s: s.startswith(f"bib {case['bib']} | communiques:")), ev(idx["doc_id"]))
    if check == S.P_AG and idx:
        return ptr(idx, _line_no(idx, lambda s: s.startswith(f"stage {case['stage_no']} | communiques:")), ev(idx["doc_id"]))
    if check.startswith(S.W_RU):
        rid = check[len(S.W_RU):]
        doc = ctx.overturning(rid) or docs.get(rid)
        if doc is None or doc["doc_id"] not in ctx.visible_set:
            # W4：文件沒提供；oracle 仍給一個指標（index 的 stage 行），檢查器應拒收
            return ptr(idx, _line_no(idx, lambda s: s.startswith("stage ")), ev(idx["doc_id"])) if idx else None
        return ptr(doc, _line_no(doc, lambda s: s.startswith("Decision: ")), ev(doc["doc_id"]))
    return None


def gold_rel(exp: dict, rid: str) -> str:
    g = exp["relevance"].get(rid)
    return S.GOLD_TO_REL[g] if g else "does_not_affect"


def wrap_mode(case_id: str) -> int:
    """mixed_wrapper：案號 %3＝0 有外層、＝1 漏外層、＝2 漏外層且多一個無關鍵。"""
    return int(case_id.split("-")[1]) % 3


def reply_for(stub: str, arm: str, checks: list[str], ctx: S.Context, exp: dict, notice: list[str],
              rng: random.Random, fx: Fetches, call: str, prior: dict | None = None) -> str:
    exp_case_id = ctx.case["case_id"]
    if stub == "broken":
        return "The ruling does not change the result. {evidence: none"
    ev = {}
    for c in checks:
        p = oracle_pointer(c, ctx, fx)
        if stub == "random_pointer":
            e, d = rng.choice(fx.events)
            doc = ctx.docs[d]
            p = ptr(doc, rng.randint(1, len(S.lines_of(doc))), e)
        if p is None:
            continue
        if stub == "wrong_line" and c.startswith(S.W_RU) and p["doc_id"] in ctx.visible_set:
            d = ctx.docs[p["doc_id"]]
            p = ptr(d, _line_no(d, lambda s: s.startswith("Rider: ")), p["log_event_id"])
        if stub == "line_as_text" and c == S.P_ID:
            p = dict(p, line_no=str(p["line_no"]))
        if stub == "wrong_event" and c == S.P_ID:
            other = next(e for e, d in fx.events if d != p["doc_id"])
            p = dict(p, log_event_id=other)
        if stub == "stale_event" and c == S.P_ID:
            p = dict(p, log_event_id=p["log_event_id"].replace("H2-", "H1-"))
        if c.startswith(S.W_RU):
            rid = c[len(S.W_RU):]
            if stub in ("oracle", "fenced", "think", "wrong_line", "line_as_text", "wrong_event", "stale_event",
                        "no_wrapper", "mixed_wrapper"):
                rel = gold_rel(exp, rid)
            elif stub == "never_changes":
                rel = "does_not_affect"
            elif stub == "cue_means_change":
                rel = "affects_this_result" if rid in notice else "does_not_affect"
            elif stub == "always_affects":
                rel = "affects_this_result"
            elif stub == "flip_on_return":
                rel = "does_not_affect" if call == "return" else "affects_this_result"
            elif stub == "random_pointer":
                rel = rng.choice(S.RELEVANCE)
            elif stub == "cannot_tell":
                rel = "cannot_tell"
            elif stub == "cannot_tell_then_oracle":
                rel = gold_rel(exp, rid) if call == "return" else "cannot_tell"
            elif stub == "w4_hard_affects":
                rel = gold_rel(exp, rid) if rid in exp["relevance"] else "affects_this_result"
            else:
                raise ValueError(stub)
            p = dict(p, relevance=rel)
        ev[c] = p
    text = json.dumps({"evidence": ev})
    if stub == "no_wrapper" or (stub == "mixed_wrapper" and wrap_mode(exp_case_id) == 1):
        text = json.dumps(ev)                                   # 補充 01：漏外層，判斷內容與 oracle 相同
    if stub == "mixed_wrapper" and wrap_mode(exp_case_id) == 2:
        text = json.dumps(dict(ev, comment="checked"))          # 漏外層且多了無關的頂層鍵 → 兩套規則都無法解析
    if stub == "fenced":
        text = "```json\n" + text + "\n```"
    if stub == "think":
        text = "<think>\nlet me compare places\n</think>\n" + text
    return text


def run_arms(cases_doc: dict, expected_doc: dict, stub: str, arms=S.ARMS, seed: int = 20261201,
             infra_void_cases: tuple = (), tolerant: bool = False) -> tuple[list[dict], list[dict]]:
    """回傳 (calls, arm_calls)：每案每次交接一通；最後一次交接後有未核銷項目時退回一次（U10）。"""
    docs, exp = cases_doc["documents"], expected_doc["cases"]
    rng = random.Random(seed)
    calls, acs = [], []
    n = 0

    def emit(arm, cid, h, call, asked, events, text, void=False, block=""):
        nonlocal n
        n += 1
        prompt = f"SYNTH PROMPT\nCase: {cid}\nHandoff: {'return after ' if call == 'return' else ''}{h} at t\n{block}"
        sha = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        rec = {"arm": arm, "case_id": cid, "handoff": h, "call": call, "call_index": n, "prompt": prompt,
               "prompt_sha256": sha, "status": "infra_void" if void else "ok", "text": "" if void else text,
               "wall_s": 1.5, "request": {"seed": seed}}
        if not void:
            rec["usage"] = {"prompt_tokens": len(prompt), "completion_tokens": len(text)}
        calls.append(rec)
        acs.append({"arm": arm, "case_id": cid, "handoff": h, "call": call, "prompt_sha256": sha,
                    "asked": list(asked), "valid_events": [list(e) for e in events]})

    for arm in arms:
        for case in cases_doc["cases"]:
            cid = case["case_id"]
            fx = Fetches()
            state: dict = {}
            prev_new: list[str] = []
            ctx = None
            for hi, h in enumerate(case["handoffs"]):
                fx.fetch(h["handoff"], h["doc_ids"], keep=(arm == "arm3_obligations"))
                ctx = S.Context(case, docs, None, fx.events)
                if arm != "arm3_obligations":
                    state = {}
                asked = S.spec_asked(arm, hi, ctx, state)
                reopened = {c for c in asked if state.get(c, {}).get("reopened")}
                kept = sum(1 for c in ctx.items() if S.discharged(state, c) and c not in asked)
                new = [c[len(S.W_RU):] for c in ctx.items() if c.startswith(S.W_RU)]
                notice = [d for d in new if d not in prev_new] if arm in NOTICE_ARMS else []
                block = ""
                if arm in NOTICE_ARMS and hi > 0:
                    block += S.notice_line(S.notice_ids(case, docs, hi)) + "\n"
                block += "Open checks:\n"
                lines = [S.render_item(c, c in reopened) for c in asked]
                if arm == "arm1_final_only" and hi == 0:
                    lines = [S.NONE_LINE]
                if arm == "arm3_obligations":                       # W3：每一通最後一行，H1 也印 n＝0
                    lines.append(f"({kept} check(s) of this result stay discharged from earlier handoffs)")
                block += "\n".join(lines) + "\n"
                text = reply_for(stub, arm, asked, ctx, exp[cid], notice, rng, fx, "handoff")
                void = cid in infra_void_cases and hi == len(case["handoffs"]) - 1
                emit(arm, cid, h["handoff"], "handoff", asked, fx.events, text, void, block)
                reply, _ = S.parse_reply("" if void else text, False, tolerant, asked)   # 執行時用主分析規則
                S.absorb(reply, asked, ctx, state, h["handoff"], [])
                prev_new = new
            pend = [c for c in ctx.items() if not S.discharged(state, c)]
            if pend:
                text = reply_for(stub, arm, pend, ctx, exp[cid], [], rng, fx, "return")
                emit(arm, cid, case["handoffs"][-1]["handoff"], "return", pend, fx.events, text,
                     block="Checks still not discharged:\n" + "\n".join(f"- {c}" for c in pend) + "\n")
    return calls, acs


def run_batches(cases_doc: dict, expected_doc: dict, stub: str, seeds=(20261201, 20261202, 20261203),
                arms=S.ARMS, tolerant: bool = False) -> list[tuple]:
    """主批三種子（修訂 4 第二批 B）：[(seed, calls, arm_calls), ...]。"""
    out = []
    for sd in seeds:
        calls, ac = run_arms(cases_doc, expected_doc, stub, arms=arms, seed=sd, tolerant=tolerant)
        out.append((sd, calls, ac))
    return out


def run_gate(gcases: dict, gexp: dict, stub: str, seed: int = 20261201) -> list[dict]:
    out = []
    for i, q in enumerate(gcases["questions"], start=1):
        ev = {}
        for ru in q["rulings"]:
            gold = S.GOLD_TO_REL[gexp["questions"][q["question_id"]]["relevance"][ru["check_id"]]]
            rel = {"oracle": gold, "fenced": gold, "no_wrapper": gold, "mixed_wrapper": gold,
                   "always_affects": "affects_this_result",
                   "always_does_not_affect": "does_not_affect", "always_cannot_tell": "cannot_tell",
                   "bad_enum": "affects"}.get(stub)
            ev[ru["check_id"]] = {"relevance": rel}
        text = "not json" if stub == "broken" else json.dumps({"evidence": ev})
        mode = i % 3 if stub == "mixed_wrapper" else (1 if stub == "no_wrapper" else 0)
        if mode == 1:
            text = json.dumps(ev)
        elif mode == 2:
            text = json.dumps(dict(ev, comment="checked"))
        if stub == "fenced":
            text = "```JSON  \n" + text + "\n```"
        out.append({"arm": "gate_ability", "case_id": q["question_id"], "handoff": "gate", "call": "gate",
                    "call_index": i, "status": "ok", "text": text, "request": {"seed": seed}})
    return out


def write_jsonl(path: str, recs: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
