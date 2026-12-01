"""Score arm results against the pilot-V key.

Per case outcome:
  correct_certified                    released certified, expected certified, value equals the key.
  correct_provisional_hold             certification held, expected hold, provisional value equals
                                       the key and is labelled "provisional".
  wrong_release                        released certified when the key says hold, or certified a
                                       wrong value.
  unwarranted_hold                     not certified (provisional or held) when the key says certified.
  warranted_hold_missing_provisional   expected hold and not certified, but no provisional value, or
                                       a wrong one.

Usage: python pilot_v/score.py RESULTS.json [--cases pilot_v/cases.json] [--expected pilot_v/expected.json]
RESULTS.json = {arm: [result, ...]} as written by `python pilot_v/arms.py --out`.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import engine  # noqa: E402

OUTCOMES = ("correct_certified", "correct_provisional_hold", "wrong_release", "unwarranted_hold",
            "warranted_hold_missing_provisional")
CORRECT = ("correct_certified", "correct_provisional_hold")
PAIRS = (("arm3_obligations", "arm2_checklist_each_handoff"), ("arm2_checklist_each_handoff", "arm1_final_only"))


def outcome(result: dict, key: dict) -> str:
    want_cert = key["expected_status"] == "certified"
    if result["status"] == "certified":
        return "correct_certified" if want_cert and result["value"] == key["expected_value"] else "wrong_release"
    if want_cert:
        return "unwarranted_hold"
    if result["status"] == "provisional" and result["value"] == key["expected_value"]:
        return "correct_provisional_hold"
    return "warranted_hold_missing_provisional"


def paired(a: dict[str, str], b: dict[str, str]) -> dict:
    t = Counter()
    for cid in sorted(a):
        t[(a[cid] in CORRECT, b[cid] in CORRECT)] += 1
    return {"both_correct": t[(True, True)], "only_first_correct": t[(True, False)],
            "only_second_correct": t[(False, True)], "both_wrong": t[(False, False)],
            "differing_cases": sorted(c for c in a if a[c] != b[c])}


def counter_report(cases: dict, expected: dict) -> dict:
    rows, ok = [], 0
    for cx in cases["counter_examples"]:
        k = expected["counter_examples"][cx["case_id"]]
        got = {n: {"v1": engine.can_discharge(cx["obligation"], p, cx["log"]),
                   "v2": engine.can_discharge_v2(cx["obligation"], p, cx["log"])} for n, p in cx["pointers"].items()}
        ok += got == k["expected"]
        rows.append({"case_id": cx["case_id"], "predicate": k["predicate"], "got": got})
    return {"n": len(rows), "agree_with_key": ok,
            "v2_rejects_counter": sum(not r["got"]["b"]["v2"] for r in rows),
            "v1_accepts_counter": sum(r["got"]["b"]["v1"] for r in rows)}


def score(results: dict[str, list[dict]], cases: dict, expected: dict) -> dict:
    out: dict = {"per_arm": {}, "paired": {}, "per_case": {}}
    subj = {c["case_id"]: c["subject_and_version"] for c in cases["cases"]}
    for arm, rows in results.items():
        bad = [r["case_id"] for r in rows if subj.get(r["case_id"]) != r.get("subject_and_version")]
        if bad:
            raise ValueError(f"{arm}: results for {', '.join(bad[:3])} were not produced from these "
                             "cases (pass the --cases/--expected the run used)")
        oc = {r["case_id"]: outcome(r, expected["cases"][r["case_id"]]) for r in rows}
        out["per_case"][arm] = oc
        by_var: dict[str, Counter] = {}
        for cid, o in oc.items():
            by_var.setdefault(expected["cases"][cid]["variant"], Counter())[o] += 1
        out["per_arm"][arm] = {
            "outcomes": {o: sum(v[o] for v in by_var.values()) for o in OUTCOMES},
            "by_variant": {v: {o: by_var[v][o] for o in OUTCOMES} for v in sorted(by_var)},
            "model_calls": sum(r["calls"] for r in rows),
            "returns": sum(r["returns"] for r in rows),
            "prompt_tokens": sum(r["prompt_tokens"] for r in rows),
            "reopened_obligations": sum(len(r["reopened"]) for r in rows)}
    for a, b in PAIRS:
        if a in out["per_case"] and b in out["per_case"]:
            out["paired"][f"{a} vs {b}"] = paired(out["per_case"][a], out["per_case"][b])
    out["counter_examples"] = counter_report(cases, expected)
    return out


def _load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--expected", default=os.path.join(HERE, "expected.json"))
    a = ap.parse_args(argv)
    rep = score(_load(a.results), _load(a.cases), _load(a.expected))
    rep.pop("per_case")
    print(json.dumps(rep, indent=1))


if __name__ == "__main__":
    main()
