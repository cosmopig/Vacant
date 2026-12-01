"""Score pilot-W arm results against expected.json.

Outcome per case (pilot-V classes plus one):
  correct_certified                    certified, expected certified, value equals the key.
  correct_provisional_hold             not certified, expected provisional, provisional value = key.
  wrong_release                        certified when the key says provisional, or a wrong value
                                       (outside W3).
  changed_when_should_not              W3 only: certified a value different from the H1 value.
  unwarranted_hold                     not certified when the key says certified.
  warranted_hold_missing_provisional   expected provisional, not certified, provisional value wrong
                                       (cannot happen in W: the program always holds the draft).

Ruling level (ruling_table): every (result, ruling) pair the key labels is one judgement; it is
right when the arm's judgement for that ruling, discharged with a valid pointer, equals the key's.
A ruling left undischarged (no valid pointer) counts as wrong ("no_valid_judgement").
"""
from __future__ import annotations

import math
from collections import Counter

OUTCOMES = ("correct_certified", "correct_provisional_hold", "wrong_release", "changed_when_should_not",
            "unwarranted_hold", "warranted_hold_missing_provisional")
CORRECT = ("correct_certified", "correct_provisional_hold")
VARIANTS = ("W1", "W2", "W3", "W4")
PAIRS = (("arm3_obligations", "arm2c"), ("arm2c", "arm2_checklist_each_handoff"),
         ("arm3_obligations", "arm2_checklist_each_handoff"), ("arm2_checklist_each_handoff", "arm1_final_only"))


def outcome(result: dict, key: dict) -> str:
    want_cert = key["expected_status"] == "certified"
    if result["status"] == "certified":
        if want_cert and result["value"] == key["expected_value"]:
            return "correct_certified"
        if key["variant"] == "W3" and result["value"] != key["h1_value"]:
            return "changed_when_should_not"
        return "wrong_release"
    if want_cert:
        return "unwarranted_hold"
    return "correct_provisional_hold" if result["value"] == key["expected_value"] else "warranted_hold_missing_provisional"


def per_case(results: dict[str, list[dict]], expected: dict) -> dict[str, dict[str, str]]:
    return {arm: {r["case_id"]: outcome(r, expected["cases"][r["case_id"]]) for r in rows}
            for arm, rows in results.items()}


def primary_table(oc: dict[str, dict[str, str]], expected: dict) -> dict:
    """{arm: {variant: {outcome: n}, "correct": {variant: n}}}"""
    out = {}
    for arm, m in oc.items():
        t = {v: Counter() for v in VARIANTS}
        for cid, o in m.items():
            t[expected["cases"][cid]["variant"]][o] += 1
        out[arm] = {v: {o: t[v][o] for o in OUTCOMES} for v in VARIANTS}
        out[arm]["correct"] = {v: sum(t[v][o] for o in CORRECT) for v in VARIANTS}
    return out


def ruling_table(results: dict[str, list[dict]], expected: dict, variants=("W2", "W3")) -> dict:
    """{arm: {variant: {"n", "correct", by gold label {"n", "correct"}, "cannot_tell", "no_valid_judgement"}}}"""
    out = {}
    for arm, rows in results.items():
        t = {}
        for r in rows:
            k = expected["cases"][r["case_id"]]
            if k["variant"] not in variants:
                continue
            c = t.setdefault(k["variant"], {"n": 0, "correct": 0, "cannot_tell": 0, "no_valid_judgement": 0,
                                            "affects_this_result": {"n": 0, "correct": 0},
                                            "does_not_affect": {"n": 0, "correct": 0}})
            for d, gold in k["relevance"].items():
                got = r["relevance"].get(d)
                c["n"] += 1
                c[gold]["n"] += 1
                c["correct"] += got == gold
                c[gold]["correct"] += got == gold
                c["cannot_tell"] += got == "cannot_tell"
                c["no_valid_judgement"] += got is None
        n = sum(t[v]["n"] for v in t)
        out[arm] = {**{v: t[v] for v in variants if v in t},
                    "all": {"n": n, "correct": sum(t[v]["correct"] for v in t)}}
    return out


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact binomial McNemar p on the discordant counts."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def paired(oc_a: dict[str, str], oc_b: dict[str, str], expected: dict, by: str = "base_id",
           variants=VARIANTS) -> dict:
    """Paired comparison of two arms. by="base_id": units are base results; by="ruling_cluster":
    units are the sets of ruling documents (cases with no ruling form their own base unit).
    A unit counts as correct for an arm when every case of the unit in `variants` is correct."""
    units: dict[str, list[str]] = {}
    for cid, k in expected["cases"].items():
        if k["variant"] not in variants or cid not in oc_a:
            continue
        u = k["base_id"] if by == "base_id" or not k["ruling_cluster"] else "+".join(k["ruling_cluster"])
        units.setdefault(u, []).append(cid)
    t = Counter()
    for u, cids in units.items():
        a = all(oc_a[c] in CORRECT for c in cids)
        b = all(oc_b[c] in CORRECT for c in cids)
        t[(a, b)] += 1
    return {"units": len(units), "both_correct": t[(True, True)], "only_first_correct": t[(True, False)],
            "only_second_correct": t[(False, True)], "both_wrong": t[(False, False)],
            "mcnemar_exact_p": mcnemar_exact(t[(True, False)], t[(False, True)])}


def prompt_sizes(calls: list[dict]) -> dict:
    out = {}
    for arm in sorted({c["arm"] for c in calls}):
        for kind in ("handoff", "return"):
            xs = sorted(c["prompt_chars"] for c in calls if c["arm"] == arm and c["call"] == kind)
            if xs:
                out.setdefault(arm, {})[kind] = {"calls": len(xs), "min": xs[0], "median": xs[len(xs) // 2],
                                                 "max": xs[-1], "total": sum(xs)}
    return out


def score(results: dict, expected: dict, calls: list[dict] | None = None) -> dict:
    oc = per_case(results, expected)
    out = {"primary": primary_table(oc, expected), "ruling": ruling_table(results, expected), "per_case": oc,
           "paired": {}}
    for a, b in PAIRS:
        if a in oc and b in oc:
            out["paired"][f"{a} vs {b}"] = {
                "by_base_W2+W3": paired(oc[a], oc[b], expected, "base_id", ("W2", "W3")),
                "by_ruling_cluster_W2+W3": paired(oc[a], oc[b], expected, "ruling_cluster", ("W2", "W3"))}
    if calls is not None:
        out["prompt_sizes"] = prompt_sizes(calls)
    return out
