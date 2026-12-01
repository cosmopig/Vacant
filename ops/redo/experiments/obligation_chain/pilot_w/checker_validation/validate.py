"""Confusion matrix of the evidence checkers against the gold labels of labelled_pointers.json.

Checkers: pw_checker.supports_v3 (used by pilot W) and engine.supports (v2, pilot V), each called
through the full gate (can_discharge_v3 / can_discharge_v2) on a freshly created obligation.
Writes confusion.json and confusion.md. Usage: python pilot_w/checker_validation/validate.py
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
PW = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(PW))
sys.path.insert(0, PW)
sys.path.insert(0, HERE)

import build_set  # noqa: E402
import engine  # noqa: E402
import pw_checker as checker  # noqa: E402

GOLD = ("supports", "does_not_support", "ambiguous")
CHECKERS = {"supports_v3": checker.can_discharge_v3, "supports_v2": engine.can_discharge_v2}


def obligation(policy: dict, item: dict, subj: str) -> dict:
    if item["rule"] == build_set.RULING:
        return checker.ruling_obligation(policy, subj, item["ruling_doc_id"])
    return next(o for o in checker.base_obligations(policy, subj) if o["policy_rule_id"] == item["rule"])


def judge(items: list[dict], cases: dict) -> list[dict]:
    policy = checker.load_policy()
    by_id = {c["case_id"]: c for c in cases["cases"]}
    logs: dict[str, list[dict]] = {}
    out = []
    for it in items:
        case = by_id[it["case_id"]]
        if it["case_id"] not in logs:
            logs[it["case_id"]] = build_set.build_log(case, cases)
        log = [dict(e) for e in logs[it["case_id"]]]
        ob = obligation(policy, it, case["subject_and_version"])
        engine.create(log, log[-1]["ts"], ob)
        out.append({**it, **{name: bool(fn(ob, it["pointer"], log)) for name, fn in CHECKERS.items()}})
    return out


def confusion(judged: list[dict], name: str) -> dict:
    t = Counter((j["gold"], "accept" if j[name] else "reject") for j in judged)
    return {g: {"accept": t[(g, "accept")], "reject": t[(g, "reject")]} for g in GOLD}


def errors(judged: list[dict], name: str) -> list[dict]:
    return [{"item_id": j["item_id"], "gold": j["gold"], "construction_rule": j["construction_rule"],
             "near_miss": j["near_miss"], "accepted": j[name]} for j in judged
            if (j["gold"] == "supports" and not j[name]) or (j["gold"] == "does_not_support" and j[name])]


def report(judged: list[dict]) -> dict:
    rep = {"n": len(judged), "gold": dict(Counter(j["gold"] for j in judged)), "checkers": {}}
    for name in CHECKERS:
        by_rule = {}
        for j in judged:
            r = by_rule.setdefault(j["construction_rule"], {"gold": j["gold"], "near_miss": j["near_miss"],
                                                             "n": 0, "accepted": 0})
            r["n"] += 1
            r["accepted"] += j[name]
        rep["checkers"][name] = {"confusion": confusion(judged, name), "errors": errors(judged, name),
                                 "by_construction_rule": dict(sorted(by_rule.items()))}
    return rep


def markdown(rep: dict) -> str:
    lines = ["# Checker validation: confusion matrix", "",
             f"{rep['n']} candidate pointers; gold labels by construction (LABELLING.md).", ""]
    for name, r in rep["checkers"].items():
        lines += [f"## {name}", "", "| gold \\ checker | accept | reject |", "|---|---|---|"]
        for g, c in r["confusion"].items():
            lines.append(f"| {g} | {c['accept']} | {c['reject']} |")
        lines += ["", f"Errors (gold supports rejected or gold does_not_support accepted): {len(r['errors'])}", "",
                  "| rule | gold | near miss | n | accepted |", "|---|---|---|---|---|"]
        for k, v in r["by_construction_rule"].items():
            lines.append(f"| {k} | {v['gold']} | {v['near_miss'] or ''} | {v['n']} | {v['accepted']} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    with open(os.path.join(HERE, "labelled_pointers.json"), encoding="utf-8") as fh:
        items = json.load(fh)["items"]
    rep = report(judge(items, build_set.load("cases.json")))
    with open(os.path.join(HERE, "confusion.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
        fh.write("\n")
    with open(os.path.join(HERE, "confusion.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown(rep))
    print(markdown(rep))


if __name__ == "__main__":
    main()
