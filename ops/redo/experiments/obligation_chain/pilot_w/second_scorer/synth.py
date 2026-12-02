"""第二判分實作的測試用合成器：照 score2 對四臂的理解產生 calls.jsonl 形狀的紀錄與假模型回覆。

不 import pilot_w 的任何程式（pw_stubs、pw_arms 都沒讀）。oracle 的指標依 LABELLING.md 的版面規則直接構造
（start list 的 `bib B | 姓名 | 車隊` 行、最新 index 的 bib 行與 stage 行、communique 的 `Decision:` 行），
relevance 取自 expected.json；不呼叫 score2.check_pointer 來產生指標（只用它決定要不要送退回那一通，
這和主實作「H2 後有未核銷項目才退回」的規則相同，見 README 規格不明 U10）。
"""
from __future__ import annotations

import json
import random


import score2 as S

NOTICE_ARMS = ("arm2c", "arm3_obligations")


def _line_no(doc: dict, pred) -> int | None:
    for i, ln in enumerate(S.lines_of(doc), start=1):
        if pred(ln):
            return i
    return None


def ptr(doc: dict, line_no: int | None, ev: str = "E001") -> dict:
    return {"log_event_id": ev, "doc_id": doc["doc_id"], "content_sha256": doc["content_sha256"],
            "line_no": line_no if line_no is not None else 1}


def oracle_pointer(check: str, ctx: S.Context) -> dict | None:
    case, docs = ctx.case, ctx.docs
    if check == S.P_ID:
        for d in ctx.visible:
            doc = docs[d]
            if doc["kind"] == "start_list" and doc.get("race_id") == case["race_id"]:
                ln = _line_no(doc, lambda s: s.startswith(f"bib {case['bib']} | {case['rider_name']} | "))
                return ptr(doc, ln)
        return None
    idx = ctx.latest_index
    if check == S.P_ST and idx:
        return ptr(idx, _line_no(idx, lambda s: s.startswith(f"bib {case['bib']} | communiques:")))
    if check == S.P_AG and idx:
        return ptr(idx, _line_no(idx, lambda s: s.startswith(f"stage {case['stage_no']} | communiques:")))
    if check.startswith(S.W_RU):
        rid = check[len(S.W_RU):]
        over = ctx.overturning(rid)
        doc = over or docs.get(rid)
        if doc is None or doc["doc_id"] not in ctx.visible_set:
            # W4：文件沒提供。oracle 仍給一個指標（index 的 stage 行），檢查器應該拒收。
            return ptr(idx, _line_no(idx, lambda s: s.startswith("stage "))) if idx else None
        return ptr(doc, _line_no(doc, lambda s: s.startswith("Decision: ")))
    return None


def gold_rel(exp: dict, rid: str) -> str:
    g = exp["relevance"].get(rid)
    return S.GOLD_TO_REL.get(g, "does_not_affect") if g else "does_not_affect"


def reply_for(stub: str, arm: str, checks: list[str], ctx: S.Context, exp: dict, notice: list[str],
              rng: random.Random) -> str:
    if stub == "broken":
        return "The ruling does not change the result. {evidence: none"
    ev = {}
    for c in checks:
        p = oracle_pointer(c, ctx)
        if stub == "random_pointer":
            d = ctx.docs[rng.choice(ctx.visible)]
            p = ptr(d, rng.randint(1, len(S.lines_of(d))))
        if stub == "wrong_line" and c.startswith(S.W_RU) and p is not None:
            d = ctx.docs[p["doc_id"]]
            p = ptr(d, _line_no(d, lambda s: s.startswith("Rider: ")))
        if stub == "line_as_text" and p is not None and c == S.P_ID:
            p = dict(p, line_no=str(p["line_no"]))
        if p is None:
            continue
        if c.startswith(S.W_RU):
            rid = c[len(S.W_RU):]
            if stub in ("oracle", "fenced", "wrong_line", "line_as_text"):
                rel = gold_rel(exp, rid)
            elif stub == "never_changes":
                rel = "does_not_affect"
            elif stub == "cue_means_change":
                rel = "affects_this_result" if rid in notice else "does_not_affect"
            elif stub == "random_pointer":
                rel = rng.choice(S.RELEVANCE)
            elif stub == "cannot_tell":
                rel = "cannot_tell"
            elif stub == "w4_hard_affects":
                rel = gold_rel(exp, rid) if rid in exp["relevance"] else "affects_this_result"
            elif stub == "always_affects":
                rel = "affects_this_result"
            else:
                raise ValueError(stub)
            p = dict(p, relevance=rel)
        ev[c] = p
    text = json.dumps({"evidence": ev})
    if stub == "fenced":
        text = "```json\n" + text + "\n```"
    return text


def run_arms(cases_doc: dict, expected_doc: dict, stub: str, arms=S.ARMS, seed: int = 20261201,
             infra_void_cases: tuple = ()) -> list[dict]:
    """依 score2 對四臂的理解產生紀錄：每案 H1、H2 各一通；H2 後有未核銷項目時退回一次。"""
    docs, exp = cases_doc["documents"], expected_doc["cases"]
    rng = random.Random(seed)
    out = []
    n = 0
    for arm in arms:
        for case in cases_doc["cases"]:
            cid = case["case_id"]
            ctxs = {h["handoff"]: S.Context(case, docs, h["doc_ids"]) for h in case["handoffs"]}
            state: dict = {}
            prev_body = None
            prev_new: list[str] = []
            for h in ("H1", "H2"):
                ctx = ctxs[h]
                if arm != "arm3_obligations":
                    state = {}
                asked = S.open_checks(arm, h, ctx, state, prev_body)
                new = ctx.new_rulings()
                notice = [d for d in new if d not in prev_new] if arm in NOTICE_ARMS else []
                text = reply_for(stub, arm, asked, ctx, exp[cid], notice, rng)
                n += 1
                void = cid in infra_void_cases and h == "H2"
                out.append({"arm": arm, "case_id": cid, "handoff": h, "call": "handoff", "call_index": n,
                            "status": "infra_void" if void else "ok", "text": "" if void else text})
                reply, _ = S.parse_reply("" if void else text)
                S.absorb(reply, asked, ctx, state, h, "handoff", [])
                if ctx.latest_index is not None:
                    prev_body = S.index_body(ctx.latest_index)
                prev_new = new
            ctx = ctxs["H2"]
            pend = [c for c in ctx.checks() if not state.get(c, {}).get("ok") or state[c].get("reopened")]
            if pend:
                text = reply_for(stub, arm, pend, ctx, exp[cid], [], rng)
                n += 1
                out.append({"arm": arm, "case_id": cid, "handoff": "H2", "call": "return", "call_index": n,
                            "status": "ok", "text": text})
    return out


def run_gate(gcases: dict, gexp: dict, stub: str) -> list[dict]:
    out = []
    for i, q in enumerate(gcases["questions"], start=1):
        ev = {}
        for ru in q["rulings"]:
            gold = S.GOLD_TO_REL[gexp["questions"][q["question_id"]]["relevance"][ru["check_id"]]]
            rel = {"oracle": gold, "always_affects": "affects_this_result",
                   "always_does_not_affect": "does_not_affect", "always_cannot_tell": "cannot_tell",
                   "bad_enum": "affects"}.get(stub)
            ev[ru["check_id"]] = {"relevance": rel}
        text = "not json" if stub == "broken" else json.dumps({"evidence": ev})
        out.append({"arm": "gate_ability", "case_id": q["question_id"], "handoff": "gate", "call": "gate",
                    "call_index": i, "status": "ok", "text": text})
    return out


def write_jsonl(path: str, recs: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


