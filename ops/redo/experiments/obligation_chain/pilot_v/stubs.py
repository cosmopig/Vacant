"""Deterministic call_model stubs for tests. No model, no network.

oracle(cases, expected)       cites the supporting line of every requested item and reports the
                              documents-derived value for the handoff (expected["value_by_handoff"]).
draft_echo(cases, expected)   like oracle, but always reports the frozen draft value.
wrong_line_once(cases, exp.)  like oracle, but in a first answer cites another rider's press line
                              for P-UNITS-FORMAT; answers to a return are correct.
"""
from __future__ import annotations

import json
import re

CASE_RE = re.compile(r"case (PV-\d+)")
HANDOFF_RE = re.compile(r"Documents \(handoff (H\d)")
ITEM_RE = re.compile(r"^- (P-[A-Z-]+):", re.M)


def _find(doc: dict, pred) -> int | None:
    for i, ln in enumerate(doc["text"].splitlines(), 1):
        if pred(ln):
            return i
    return None


def _lines(cases: dict, case: dict, h: dict) -> dict[str, dict]:
    docs = {d: cases["documents"][d] for d in h["doc_ids"]}
    by_kind = lambda k: [d for d in h["doc_ids"] if docs[d]["kind"] == k]  # noqa: E731
    out = {}
    sl = by_kind("start_list")[0]
    out["P-IDENTITY-BIB"] = {"doc_id": sl, "line_no": _find(docs[sl], lambda ln: ln.startswith(f"bib {case['bib']} | "))}
    src = case["draft"]["source_doc_id"]
    tag = f"{case['draft']['value']}. {case['rider_name']} ("
    out["P-UNITS-FORMAT"] = {"doc_id": src, "line_no": _find(cases["documents"][src], lambda ln: ln.startswith(tag))}
    li = by_kind("ledger_index")[-1]
    out["P-STATUS-AS-OF-CUTOFF"] = {"doc_id": li, "line_no": _find(
        docs[li], lambda ln: ln.startswith(f"bib {case['bib']} | communiques:"))}
    out["P-AGGREGATE-CLOSED"] = {"doc_id": li, "line_no": _find(
        docs[li], lambda ln: ln.startswith(f"stage {case['stage_no']} | communiques:"))}
    out["_other_rider_line"] = {"doc_id": src, "line_no": _find(
        cases["documents"][src], lambda ln: re.match(r"\d+\. ", ln) and not ln.startswith(tag))}
    return out


def _make(cases: dict, expected: dict, value_of, wrong_first: bool = False):
    by_id = {c["case_id"]: c for c in cases["cases"]}

    def call_model(prompt: str) -> str:
        case = by_id[CASE_RE.search(prompt).group(1)]
        hid = HANDOFF_RE.search(prompt).group(1)
        h = next(x for x in case["handoffs"] if x["handoff"] == hid)
        lines = _lines(cases, case, h)
        is_return = prompt.startswith("Your previous answer")
        ev = {}
        for r in ITEM_RE.findall(prompt):
            ev[r] = lines[r]
            if wrong_first and not is_return and r == "P-UNITS-FORMAT":
                ev[r] = lines["_other_rider_line"]
        return json.dumps({"value": value_of(case, hid), "evidence": ev})
    return call_model


def oracle(cases: dict, expected: dict):
    return _make(cases, expected, lambda c, h: expected["cases"][c["case_id"]]["value_by_handoff"][h])


def draft_echo(cases: dict, expected: dict):
    return _make(cases, expected, lambda c, h: c["draft"]["value"])


def wrong_line_once(cases: dict, expected: dict):
    return _make(cases, expected, lambda c, h: expected["cases"][c["case_id"]]["value_by_handoff"][h], True)


STUBS = {"oracle": oracle, "draft_echo": draft_echo, "wrong_line_once": wrong_line_once}
