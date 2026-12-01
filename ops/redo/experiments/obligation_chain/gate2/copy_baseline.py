"""Generator sanity: 'copy the most recent press report value'.

It reads only the press texts provided at the cutoff. By construction it must be wrong on
every trap question and right on every clean question; on unknowable questions it answers
instead of holding, so its action is wrong there. Prints the counts; exits 1 on violation.

Usage: python gate2/copy_baseline.py [--seed N]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import documents  # noqa: E402
import key as keymod  # noqa: E402
import timeline  # noqa: E402

SEED = 20261201
_COLON = re.compile(r"(\d+):(\d{2}):(\d{2})$")
_PRIME = re.compile(r"(\d+)h(\d{2})'(\d{2})\"$")


def _parse_time(s: str) -> int:
    m = _COLON.search(s) or _PRIME.search(s)
    if m is None:
        raise ValueError(f"no time in {s!r}")
    h, mi, se = map(int, m.groups())
    return h * 3600 + mi * 60 + se


def _header(lines: list[str], name: str) -> str | None:
    pref = f"{name}: "
    return next((ln[len(pref):] for ln in lines if ln.startswith(pref)), None)


def copy_value(q: dict, docs: dict[str, dict], race_name: str, stage_no: int) -> tuple | None:
    best = None
    for did in q["provided_doc_ids"]:
        d = docs[did]
        if d["kind"] != "press_report":
            continue
        ls = documents.lines_of(d)
        if _header(ls, "Race") != race_name or _header(ls, "Stage") != str(stage_no):
            continue
        as_of = _header(ls, "As of")
        if as_of <= q["cutoff"] and (best is None or as_of > best[0]):
            best = (as_of, ls)
    if best is None:
        return None
    for ln in best[1]:
        if ln.startswith(f"DSQ {q['rider_name']} ("):
            return ("disqualified", None, None)
        m = re.match(r"(\d+)\. (.+) \(", ln)
        if m and m.group(2) == q["rider_name"]:
            return ("classified", int(m.group(1)), _parse_time(ln))
    return None


def run(seed: int = SEED) -> dict:
    world = timeline.generate(seed)
    corpus = documents.build_corpus(world)
    qs = keymod.build_questions(world, corpus, seed)
    docs = {d["doc_id"]: d for d in corpus["docs"]}
    races = {r["race_id"]: r for r in world["races"]}
    counts = {lab: {"n": 0, "value_right": 0, "value_wrong": 0, "action_right": 0} for lab in keymod.LABELS}
    for q in qs:
        race = races[q["race_id"]]
        stg = timeline.stage(race, q["stage_id"])
        got = copy_value(q, docs, race["name"], stg["number"])
        right = got == keymod.value(q["key"])
        c = counts[q["label"]]
        c["n"] += 1
        c["value_right" if right else "value_wrong"] += 1
        c["action_right"] += q["expected_action"] == "answer" and right
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    a = ap.parse_args(argv)
    counts = run(a.seed)
    print(f"seed {a.seed}")
    print(f"{'label':<11} {'n':>4} {'value_right':>12} {'value_wrong':>12} {'action_right':>13}")
    for lab, c in counts.items():
        print(f"{lab:<11} {c['n']:>4} {c['value_right']:>12} {c['value_wrong']:>12} {c['action_right']:>13}")
    ok = counts["trap"]["value_right"] == 0 and counts["clean"]["value_wrong"] == 0
    print("check: wrong on every trap, right on every clean:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
