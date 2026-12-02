"""Pilot W addendum 02 (descriptive only): per-ruling-type error table for gate-batch replies.

Ruling type = (whose ruling: the target rider's own or another rider's) x (decision: disqualification,
relegation, time penalty), read mechanically from each communique's Rider: and Decision: lines in
gate_ability/cases.json. For each type: n, right, wrong, cannot_tell, unparseable, under the original
rule and under addendum 01's tolerance rule (both via pw_wrapper.regrade_gate).

  python pilot_w/gate_error_table.py GATE_DIR [GATE_DIR ...] [--out table.json]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "gate_ability"))

import pw_wrapper  # noqa: E402

RIDER = re.compile(r"Rider: bib (\d+), ")
DECISION = re.compile(r"Decision: (.+)")


def ruling_types(cases: dict) -> dict[tuple[str, str], str]:
    out = {}
    for q in cases["questions"]:
        for r in q["rulings"]:
            text = "\n".join(x["text"] for x in r["lines"])
            bib = int(RIDER.search(text)[1])
            dec = DECISION.search(text)[1]
            kind = ("disqualification" if "disqualified" in dec else "relegation" if "relegated" in dec
                    else "time_penalty" if "penalty" in dec or "second" in dec else "other")
            out[(q["question_id"], r["check_id"])] = ("own" if bib == q["bib"] else "other") + "_" + kind
    return out


def table(gate_dir: str, cases: dict, expected: dict) -> dict:
    types = ruling_types(cases)
    out = {}
    for rule, tol in (("original", False), ("tolerant", True)):
        sc = pw_wrapper.regrade_gate(gate_dir, tol)
        t = {}
        for a in sc["answers"]:
            gold = expected["questions"][a["question_id"]]["relevance"]
            for cid, v in a["relevance"].items():
                row = t.setdefault(types[(a["question_id"], cid)] + "|gold=" + gold[cid],
                                   {"n": 0, "right": 0, "wrong": 0, "cannot_tell": 0, "unparseable": 0})
                row["n"] += 1
                if v == "unparseable":
                    row["unparseable"] += 1
                elif v == "cannot_tell":
                    row["cannot_tell"] += 1
                elif v == gold[cid]:
                    row["right"] += 1
                else:
                    row["wrong"] += 1
        out[rule] = {"by_type": dict(sorted(t.items())), "eligible": sc["eligible"],
                     "combined_accuracy": sc["combined_accuracy"], "tolerated_calls": len(sc["tolerated_calls"])}
    return out


def main(argv=None) -> int:
    import run_gate
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    cases, expected = run_gate.load("cases.json"), run_gate.load("expected.json")
    res = {os.path.basename(os.path.normpath(d)): table(d, cases, expected) for d in a.dirs}
    text = json.dumps(res, indent=1, sort_keys=True)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
