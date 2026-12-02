"""Pilot-W main batch over three sampling seeds: the decision rule, noise and cost (revision 4, second
batch; SPEC_CHANGES_REV4.md B, C, U2, U14).

Reads one output directory per seed (written by `pw_run_model.py --target arms`): `cases_out.jsonl`,
`calls.jsonl`, `arm_calls.jsonl`, `run_manifest.json`. Nothing here calls a model.

  python pilot_w/pw_combine.py OUT_S1 OUT_S2 OUT_S3 [--exclude disagreements.json] [--strict-sensitivity]
      [--infra-void-sensitivity] [--out combined.json]

--exclude: [[seed, case_id], ...] (SPEC V10) or {"<seed>": [case_id, ...]} — (seed, case) pairs dropped from every arm (U14: the two scorers
disagree). --strict-sensitivity: also drop every (seed, case) with a call that was read (asked not empty)
and parses only under the lenient rule (U2, V6). --infra-void-sensitivity: drop every (seed, case) with an
infra_void call in any arm (W8).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pw_arms  # noqa: E402
import pw_score  # noqa: E402

A, C = "arm3_obligations", "arm2c"
W23 = ("W2", "W3")


def _jsonl(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def load_seed(out_dir: str) -> dict:
    with open(os.path.join(out_dir, "run_manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)
    seed = man["sampling"]["seed"]  # SPEC W2: the manifest is the source; every call must agree
    calls = _jsonl(os.path.join(out_dir, "calls.jsonl"))
    bad = [c.get("call_index") for c in calls if (c.get("request") or {}).get("seed") != seed]
    if bad:
        raise ValueError(f"{out_dir}: request.seed differs from run_manifest sampling.seed {seed} in calls {bad[:5]}")
    cases = _jsonl(os.path.join(out_dir, "cases_out.jsonl"))
    if any(r.get("seed") != seed for r in cases):
        raise ValueError(f"{out_dir}: cases_out.jsonl seed differs from run_manifest")
    return {"dir": out_dir, "seed": str(seed), "cases": cases, "calls": calls,
            "arm_calls": _jsonl(os.path.join(out_dir, "arm_calls.jsonl")), "manifest": man}


def infra_void_cases(run: dict) -> set[str]:
    """Case ids with an infra_void call in any arm (SPEC W8)."""
    return {c["case_id"] for c in run["calls"] if c.get("status") == "infra_void"}


def strict_only_cases(run: dict) -> set[str]:
    """Case ids with a read call that parses leniently but not strictly (U2, V6)."""
    if len(run["calls"]) != len(run["arm_calls"]):
        raise ValueError(f"{run['dir']}: calls.jsonl and arm_calls.jsonl differ in length")
    out = set()
    for c, a in zip(run["calls"], run["arm_calls"]):
        if (c.get("arm"), c.get("case_id")) != (a["arm"], a["case_id"]):
            raise ValueError(f"{run['dir']}: calls.jsonl and arm_calls.jsonl out of step")
        if a["asked"] and pw_arms.parse_reply(c.get("text") or "") is not None \
                and pw_arms.parse_reply(c.get("text") or "", strict=True) is None:
            out.add(a["case_id"])
    return out


def cost(run: dict) -> dict:
    out = {}
    n_cases = {}
    for r in run["cases"]:
        n_cases[r["arm"]] = n_cases.get(r["arm"], 0) + 1
    for c in run["calls"]:
        t = out.setdefault(c["arm"], {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "tokens_missing": 0,
                                      "wall_s": 0.0, "returns": 0})
        t["calls"] += 1
        u = c.get("usage") or {}
        if isinstance(u.get("prompt_tokens"), int) and isinstance(u.get("completion_tokens"), int):
            t["prompt_tokens"] += u["prompt_tokens"]
            t["completion_tokens"] += u["completion_tokens"]
        else:
            t["tokens_missing"] += 1
        t["wall_s"] += float(c.get("wall_s") or 0.0)
        t["returns"] += c.get("call") == "return"
    for arm, t in out.items():
        n = n_cases.get(arm, 0) or 1
        t["wall_s"] = round(t["wall_s"], 3)
        t["per_case"] = {k: round(t[k] / n, 3) for k in ("calls", "prompt_tokens", "completion_tokens", "wall_s",
                                                          "returns")}
    return out


def combine(runs: list[dict], expected: dict, exclude: dict[str, set[str]] | None = None) -> dict:
    exclude = exclude or {}
    keys = expected["cases"]
    per_seed, oc_by_seed = [], {}
    for run in runs:
        drop = exclude.get(run["seed"], set())
        oc: dict[str, dict[str, str]] = {}
        for r in run["cases"]:
            if r["case_id"] not in drop:
                oc.setdefault(r["arm"], {})[r["case_id"]] = r["outcome"]
        oc_by_seed[run["seed"]] = oc
        corr = {arm: {v: sum(1 for cid, o in m.items() if keys[cid]["variant"] == v and o in pw_score.CORRECT)
                      for v in pw_score.VARIANTS} for arm, m in oc.items()}
        bad = {arm: sum(1 for cid, o in m.items() if keys[cid]["variant"] in W23
                        and o in ("wrong_release", "changed_when_should_not")) for arm, m in oc.items()}
        paired = {}
        if A in oc and C in oc:
            paired = {"by_base_W2+W3": pw_score.paired(oc[A], oc[C], expected, "base_id", W23),
                      "by_case_W2+W3": _paired_cases(oc[A], oc[C], keys)}
        per_seed.append({"seed": run["seed"], "dir": run["dir"], "excluded_cases": sorted(drop),
                         "correct": corr, "w2_plus_w3": {a: corr[a]["W2"] + corr[a]["W3"] for a in corr},
                         "wrong_release_plus_cwsn_w2_w3": bad, "paired_arm3_vs_arm2c": paired, "cost": cost(run)})
    arms = sorted(set().union(*[set(s["w2_plus_w3"]) for s in per_seed]))
    tot = {a: sum(s["w2_plus_w3"].get(a, 0) for s in per_seed) for a in arms}
    w1 = {a: sum(s["correct"].get(a, {}).get("W1", 0) for s in per_seed) for a in arms}
    bad = {a: sum(s["wrong_release_plus_cwsn_w2_w3"].get(a, 0) for s in per_seed) for a in arms}
    diffs = [s["w2_plus_w3"].get(A, 0) - s["w2_plus_w3"].get(C, 0) for s in per_seed]
    groups = {}
    for oc in oc_by_seed.values():
        for cid, k in keys.items():
            if k["variant"] not in W23 or cid not in oc.get(A, {}) or cid not in oc.get(C, {}):
                continue
            g = groups.setdefault(k["base_id"], 0)
            a_ok = oc[A][cid] in pw_score.CORRECT
            c_ok = oc[C][cid] in pw_score.CORRECT
            groups[k["base_id"]] = g + int(a_ok) - int(c_ok)
    all_bases = {k["base_id"] for k in keys.values() if k["variant"] in W23}
    excluded_groups = sorted(all_bases - set(groups))  # SPEC W9: not counted, reported
    pos, neg = sum(1 for v in groups.values() if v > 0), sum(1 for v in groups.values() if v < 0)
    rules = {"1_total_diff_ge_12": tot.get(A, 0) - tot.get(C, 0) >= 12,
             "2_each_seed_diff_gt_0": len(diffs) == len(runs) and all(d > 0 for d in diffs),
             "3_groups_better_minus_worse_ge_3": pos - neg >= 3,
             "4_bad_releases_not_more": bad.get(A, 0) <= bad.get(C, 0),
             "5_w1_correct_not_less_by_more_than_6": w1.get(A, 0) >= w1.get(C, 0) - 6}
    noise = {}
    for a in arms:
        xs = [s["w2_plus_w3"].get(a, 0) for s in per_seed]
        common = set.intersection(*[set(oc_by_seed[s["seed"]].get(a, {})) for s in per_seed]) if per_seed else set()
        same = [cid for cid in common if len({oc_by_seed[s["seed"]][a][cid] for s in per_seed}) == 1]
        pairs = {}
        for i in range(len(per_seed)):
            for j in range(i + 1, len(per_seed)):
                si, sj = oc_by_seed[per_seed[i]["seed"]].get(a, {}), oc_by_seed[per_seed[j]["seed"]].get(a, {})
                both = set(si) & set(sj)
                pairs[f"{per_seed[i]['seed']}-{per_seed[j]['seed']}"] = \
                    f"{sum(1 for cid in both if si[cid] == sj[cid])}/{len(both)}"
        noise[a] = {"w2_plus_w3_per_seed": xs, "range": max(xs) - min(xs) if xs else 0,
                    "case_agreement_all_seeds": f"{len(same)}/{len(common)}", "case_agreement_pairs": pairs}
    costs = {}
    for a in arms:
        t = {k: sum(s["cost"].get(a, {}).get(k, 0) for s in per_seed)
             for k in ("calls", "prompt_tokens", "completion_tokens", "tokens_missing", "wall_s", "returns")}
        n = sum(sum(1 for r in run["cases"] if r["arm"] == a) for run in runs) or 1  # SPEC W7: all cases
        t["wall_s"] = round(t["wall_s"], 3)
        t["per_case"] = {k: round(t[k] / n, 3) for k in ("calls", "prompt_tokens", "completion_tokens", "wall_s",
                                                          "returns")}
        costs[a] = t
    return {"seeds": [s["seed"] for s in per_seed], "per_seed": per_seed,
            "total": {"w2_plus_w3": tot, "w1_correct": w1, "wrong_release_plus_cwsn_w2_w3": bad,
                      "arm3_minus_arm2c_per_seed": diffs, "groups": groups, "groups_better": pos, "groups_worse": neg,
                      "groups_excluded": excluded_groups},
            "rules": rules, "direction": all(rules.values()), "noise": noise, "cost": costs}


def _paired_cases(oc_a: dict, oc_b: dict, keys: dict) -> dict:
    b = c = both = neither = 0
    for cid in oc_a:
        if keys[cid]["variant"] not in W23 or cid not in oc_b:
            continue
        x, y = oc_a[cid] in pw_score.CORRECT, oc_b[cid] in pw_score.CORRECT
        both += x and y
        neither += not x and not y
        b += x and not y
        c += y and not x
    return {"units": both + neither + b + c, "both_correct": both, "only_first_correct": b, "only_second_correct": c,
            "both_wrong": neither, "mcnemar_exact_p": pw_score.mcnemar_exact(b, c)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--exclude")
    ap.add_argument("--strict-sensitivity", action="store_true")
    ap.add_argument("--infra-void-sensitivity", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    with open(os.path.join(HERE, "expected.json"), encoding="utf-8") as fh:
        expected = json.load(fh)
    runs = [load_seed(d) for d in a.dirs]
    excl: dict[str, set[str]] = {}
    if a.exclude:
        with open(a.exclude, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, list):  # SPEC V10: [[seed, case_id], ...] as compare.py --exclude-out writes it
            for seed, cid in raw:
                excl.setdefault(str(seed), set()).add(cid)
        else:
            excl = {str(k): set(v) for k, v in raw.items()}
    if a.strict_sensitivity:
        for r in runs:
            excl.setdefault(r["seed"], set()).update(strict_only_cases(r))
    if a.infra_void_sensitivity:
        for r in runs:
            excl.setdefault(r["seed"], set()).update(infra_void_cases(r))
    out = combine(runs, expected, excl)
    text = json.dumps(out, indent=1, sort_keys=True, ensure_ascii=False)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(json.dumps({"direction": out["direction"], "rules": out["rules"], "total": out["total"]["w2_plus_w3"]},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
