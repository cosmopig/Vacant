"""Shallow guesses: can a rule that never compares positions or times answer the questions?

Surface features of one (result, ruling) judgement, read only from what the prompt shows:
  n_rulings   how many rulings this result has to judge (1, 2)
  own         the ruling is about the target rider itself
  decision    disqualification / relegation / time_penalty / overturn (from the Decision line)
  partner     the other ruling of the same result: its owner (target or not) and decision, or none
  bib_rel     the ruled rider's bib against the target's: lt / gt / eq
  order       the ruling's place among the judged rulings, in the order the prompt lists them
  penalty     none / <= 20 s / > 20 s
  line_len    characters of the ruling's Rider + Decision lines, binned over the batch
  prompt_len  characters of the prompt (main batch: the arm2 H2 handoff prompt), binned
Lengths are split at the median (LENGTH_BINS = 2); the builders and tests hold that split to the
thresholds. report() also gives quartile bins (4) and, for both, chance_baseline(): the best tree on
the same questions with the key's labels shuffled. A depth-2 tree over nine features has many
leaves for 72 rulings, so it fits even shuffled labels well; with quartile bins the median shuffle
already beats 65 % and is gate-eligible, so no question set can pass there.
A rule maps feature values to a judgement. Enumerated exhaustively:
  ruling level  every depth <= 2 decision tree (a root feature, then per root value any second
                feature or none; every leaf may answer either way). The best tree takes the majority
                in each leaf. For the gate, eligibility is decided exactly over every leaf labelling.
  result level  every single-feature and two-feature rule (one judgement per cell of the feature
                product, every labelling of the cells); a result is right when pw_checker.recompute of
                the rulings judged affecting gives the key's value.

requires_comparison(question): every ruling of the question is of a kind whose answer depends on
the draft source's positions and times (comparison_label computes it from them and agrees with the
key) and the batch also holds a ruling with the same decision and the same own / not-own whose
answer is the opposite. Only a disqualification of the target itself is answerable without
comparing anything; the builder generates none.
"""
from __future__ import annotations

import collections
import itertools
import os
import re
import sys


HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import engine  # noqa: E402
import pw_arms  # noqa: E402
import pw_checker  # noqa: E402
import pw_stubs  # noqa: E402

FEATURES = ("n_rulings", "own", "decision", "partner", "bib_rel", "order", "penalty", "line_len", "prompt_len")
A, N = "affects_this_result", "does_not_affect"
RULE = {"combined_min": 0.70, "per_class_min": 0.50}


def _decision(text: str) -> tuple[str, int | None]:
    m = pw_checker.PENALTY_TEXT.fullmatch(text)
    if m:
        return "time_penalty", int(m.group(1))
    if text == "disqualified from the stage":
        return "disqualification", None
    if text.startswith("relegated to the back"):
        return "relegation", None
    return "overturn" if pw_checker.OVERTURN_TEXT.search(text) else "other", None


def _ruling(lines: list[str], bib: int) -> dict:
    rider = next(x for x in lines if x.startswith("Rider: "))
    dec = next(x for x in lines if x.startswith("Decision: "))
    m = engine.RIDER_LINE.fullmatch(rider)
    d, pen = _decision(dec[len("Decision: "):])
    rb = int(m.group(1))
    return {"ruled_bib": rb, "ruled_name": m.group(2), "decision": d, "penalty_s": pen,
            "own": rb == bib, "bib_rel": "eq" if rb == bib else "lt" if rb < bib else "gt",
            "penalty": "none" if pen is None else "<=20" if pen <= 20 else ">20",
            "line_chars": len(rider) + len(dec)}


LENGTH_BINS = 2
BIN_SCHEMES = (LENGTH_BINS, 4)
N_SHUFFLES = 10


def _cut_points(xs: list[int], bins: int) -> list[int]:
    s = sorted(xs)
    return [s[len(s) * q // bins] for q in range(1, bins)]


def length_cuts(units: list[dict], bins: int | None = None) -> dict[str, list[int]]:
    """Cut points of the two length features on units (median for 2 bins, quantiles otherwise)."""
    bins = bins or LENGTH_BINS
    return {"line_chars": _cut_points([r["line_chars"] for u in units for r in u["rulings"]], bins),
            "prompt_chars": _cut_points([u["prompt_chars"] for u in units], bins)}


def _bin(x: int, cuts: list[int]) -> int:
    return sum(x >= c for c in cuts)


def _finish(units: list[dict], bins: int | None = None, cuts: dict | None = None) -> list[dict]:
    """Fill in the features; length bins from cuts (another batch's, for transfer) or units' own."""
    cuts = cuts or length_cuts(units, bins)
    for u in units:
        b = _bin(u["prompt_chars"], cuts["prompt_chars"])
        for i, r in enumerate(u["rulings"], 1):
            o = [x for x in u["rulings"] if x is not r]
            r.update(line_len=_bin(r["line_chars"], cuts["line_chars"]), prompt_len=b,
                     n_rulings=len(u["rulings"]), order=i,
                     partner="+".join(("own_" if x["own"] else "other_") + x["decision"] for x in o) or "none")
    return units


def main_units(cases: dict, expected: dict, variants=("W2", "W3"), bins: int | None = None) -> list[dict]:
    """One unit per main case: its H2 rulings with features, gold labels and what recompute needs."""
    _, calls = pw_arms.run_all(cases, lambda arm: pw_stubs.make("never_changes"), arms=("arm2_checklist_each_handoff",))
    chars = {c["case_id"]: c["prompt_chars"] for c in calls if c["handoff"] == "H2" and c["call"] == "handoff"}
    docs = cases["documents"]
    units = []
    for c in cases["cases"]:
        k = expected["cases"][c["case_id"]]
        if k["variant"] not in variants:
            continue
        rs = []
        for d in c["handoffs"][-1]["doc_ids"]:
            if d in k["relevance"]:
                rs.append({"doc_id": d, "gold": k["relevance"][d], **_ruling(docs[d]["text"].splitlines(), c["bib"])})
        units.append({"id": c["case_id"], "variant": k["variant"], "kind": k["kind"], "rulings": rs,
                      "prompt_chars": chars[c["case_id"]], "expected_value": k["expected_value"],
                      "result": {"bib": c["bib"], "rider_name": c["rider_name"], "value": c["draft"]["value"],
                                 "source_doc_id": c["draft"]["source_doc_id"]},
                      "source": docs[c["draft"]["source_doc_id"]]["text"]})
    return _finish(units, bins)


def gate_units(cases: dict, expected: dict, bins: int | None = None) -> list[dict]:
    import gate_ability.run_gate as run_gate
    units = []
    for q in cases["questions"]:
        k = expected["questions"][q["question_id"]]
        rs = [{"doc_id": r["doc_id"], "gold": k["relevance"][r["check_id"]],
               **_ruling([x["text"] for x in r["lines"]], q["bib"])} for r in q["rulings"]]
        units.append({"id": q["question_id"], "variant": k["variant"], "kind": k["kind"], "rulings": rs,
                      "prompt_chars": len(run_gate.render(q)), "result_lines": [x["text"] for x in q["result_lines"]],
                      "rider_name": q["rider_name"]})
    return _finish(units, bins)


# ---- ruling level -------------------------------------------------------------------------------

def _rows(units):
    return [(r, u) for u in units for r in u["rulings"]]


def _leaf_counts(rows, f2):
    c = collections.defaultdict(lambda: [0, 0])
    for r, _ in rows:
        c[r[f2] if f2 else None][0 if r["gold"] == A else 1] += 1
    return list(c.values())


def best_ruling_rule(units: list[dict]) -> dict:
    """Best depth <= 2 tree by accuracy over every ruling of units."""
    rows = _rows(units)
    best = {"correct": -1}
    for f1 in (None,) + FEATURES:
        groups = collections.defaultdict(list)
        for r, u in rows:
            groups[r[f1] if f1 else None].append((r, u))
        total, chosen = 0, {}
        for v, sub in groups.items():
            opts = [(sum(max(a, b) for a, b in _leaf_counts(sub, f2)), f2) for f2 in (None,) + FEATURES if f2 != f1]
            got, f2 = max(opts, key=lambda x: x[0])
            total += got
            chosen[str(v)] = f2
        if total > best["correct"]:
            best = {"correct": total, "root": f1, "second": chosen}
    best["n"] = len(rows)
    best["accuracy"] = best["correct"] / len(rows)
    return best


def _frontier(cells) -> list[int]:
    """max correct-N for each count of correct-A, over every labelling of the cells (-1: unreachable)."""
    f = [0]
    for a, b in cells:
        g = [-1] * (len(f) + a)
        for i, v in enumerate(f):
            if v >= 0:
                g[i] = max(g[i], v + b)
                g[i + a] = max(g[i + a], v)
        f = g
    return f


def _maxplus(f: list[int], g: list[int]) -> list[int]:
    h = [-1] * (len(f) + len(g) - 1)
    for i, x in enumerate(f):
        if x >= 0:
            for j, y in enumerate(g):
                if y >= 0 and x + y > h[i + j]:
                    h[i + j] = x + y
    return h


def gate_rule_eligible(units: list[dict]) -> dict:
    """Is any depth <= 2 tree eligible on the gate's ruling-level rule? Exact: max-plus over leaves."""
    rows = _rows(units)
    tot_a = sum(1 for r, _ in rows if r["gold"] == A)
    tot_n = len(rows) - tot_a
    best = {"eligible": False, "best_combined_with_both_classes_ok": 0.0, "root": None}
    for f1 in (None,) + FEATURES:
        groups = collections.defaultdict(list)
        for r, u in rows:
            groups[r[f1] if f1 else None].append((r, u))
        f = [0]
        for sub in groups.values():
            br = None
            for f2 in (None,) + FEATURES:
                if f2 != f1:
                    x = _frontier(_leaf_counts(sub, f2))
                    br = x if br is None else [max(p, q) for p, q in zip(br, x)]
            f = _maxplus(f, br)
        for ca, cn in enumerate(f):
            if cn < 0 or ca / tot_a < RULE["per_class_min"] or cn / tot_n < RULE["per_class_min"]:
                continue
            comb = (ca + cn) / (tot_a + tot_n)
            if comb > best["best_combined_with_both_classes_ok"]:
                best.update(best_combined_with_both_classes_ok=comb, root=f1, affects_rate=ca / tot_a,
                            does_not_affect_rate=cn / tot_n)
            if comb >= RULE["combined_min"]:
                best["eligible"] = True
    best["n_affects"], best["n_does_not_affect"] = tot_a, tot_n
    return best


# ---- result level (main batch) -------------------------------------------------------------------

def _acceptable(u: dict) -> set[tuple[int, ...]]:
    """Label vectors (1 = affects) for u's rulings under which the program releases the key's value."""
    out = set()
    docs = {r["doc_id"]: {"kind": "jury_communique", "text": f"Rider: bib {r['ruled_bib']}, {r['ruled_name']} (x)\n"
                          + _decision_line(r)} for r in u["rulings"]}
    docs[u["result"]["source_doc_id"]] = {"kind": "press_report", "text": u["source"]}
    for bits in itertools.product((0, 1), repeat=len(u["rulings"])):
        cited = [r["doc_id"] for r, b in zip(u["rulings"], bits) if b]
        if pw_checker.recompute(u["result"], cited, docs) == u["expected_value"]:
            out.add(bits)
    return out


def _decision_line(r: dict) -> str:
    return {"disqualification": "Decision: disqualified from the stage",
            "relegation": "Decision: relegated to the back of the rider's finishing group",
            "time_penalty": f"Decision: time penalty of {r['penalty_s']} seconds"}[r["decision"]]


def best_result_rule(units: list[dict]) -> dict:
    """Best single- or two-feature rule by the number of results released with the key's value."""
    acc = [_acceptable(u) for u in units]
    best = {"correct": -1}
    for fs in [(f,) for f in FEATURES] + list(itertools.combinations(FEATURES, 2)):
        cells = sorted({tuple(r[f] for f in fs) for u in units for r in u["rulings"]}, key=str)
        ix = {c: i for i, c in enumerate(cells)}
        groups = collections.Counter()
        for u, ok in zip(units, acc):
            cs = tuple(ix[tuple(r[f] for f in fs)] for r in u["rulings"])
            groups[(cs, frozenset(ok))] += 1
        groups = list(groups.items())
        top, arg = -1, 0
        for lab in range(2 ** len(cells)):
            sc = 0
            for (cs, ok), n in groups:
                if tuple((lab >> c) & 1 for c in cs) in ok:
                    sc += n
            if sc > top:
                top, arg = sc, lab
        if top > best["correct"]:
            best = {"correct": top, "features": list(fs),
                    "affects_cells": [list(map(str, c)) for c in cells if (arg >> ix[c]) & 1]}
    best["n"] = len(units)
    return best


# ---- requires comparison --------------------------------------------------------------------------

def _press(lines) -> list[tuple[int, str, int]]:
    out = []
    for ln in lines:
        m = engine.RESULT_LINE.fullmatch(ln)
        if m:
            out.append((int(m.group(1)), m.group(2), pw_checker._seconds(m.group(4))))
    return out


def comparison_label(rows, target: str, r: dict) -> str | None:
    """The answer from the draft source's places and times alone; None if it needs no comparison."""
    me = next(x for x in rows if x[1] == target)
    behind = [x for x in rows if x[0] > me[0]]
    if r["own"]:
        if r["decision"] == "relegation":
            return A if any(x[2] == me[2] for x in behind) else N
        if r["decision"] == "time_penalty":
            return A if any(x[2] < me[2] + r["penalty_s"] for x in behind) else N
        return None
    him = next(x for x in rows if x[1] == r["ruled_name"])
    ahead = him[0] < me[0]
    if r["decision"] == "disqualification":
        return A if ahead else N
    if r["decision"] == "relegation":
        return A if ahead and him[2] == me[2] else N
    if r["decision"] == "time_penalty":
        return A if ahead and him[2] + r["penalty_s"] > me[2] else N
    return None


def requires_comparison(units: list[dict]) -> dict[str, bool]:
    both = collections.defaultdict(set)
    for u in units:
        for r in u["rulings"]:
            both[(r["own"], r["decision"])].add(r["gold"])
    out = {}
    for u in units:
        rows = _press(u["source"].splitlines() if "source" in u else u["result_lines"])
        name = u["result"]["rider_name"] if "result" in u else u["rider_name"]
        out[u["id"]] = all(comparison_label(rows, name, r) == r["gold"] and both[(r["own"], r["decision"])] == {A, N}
                           for r in u["rulings"])
    return out


def chance_baseline(units: list[dict], n: int = N_SHUFFLES) -> dict:
    """Best depth-2 tree and gate eligibility when the gold labels are shuffled across rulings
    (random.Random(k), k < n): what the enumeration fits with no rule in the labels at all."""
    import random
    gold = [r["gold"] for u in units for r in u["rulings"]]
    accs, elig = [], 0
    for k in range(n):
        lab = gold[:]
        random.Random(k).shuffle(lab)
        it = iter(lab)
        units_k = [dict(u, rulings=[dict(r, gold=next(it)) for r in u["rulings"]]) for u in units]
        accs.append(best_ruling_rule(units_k)["accuracy"])
        elig += gate_rule_eligible(units_k)["eligible"]
    accs.sort()
    return {"shuffles": n, "ruling_accuracy_min": accs[0], "ruling_accuracy_median": accs[n // 2],
            "ruling_accuracy_max": accs[-1], "gate_eligible": elig}


# ---- cross-batch transfer (the criterion, revision 2 addendum) -----------------------------------
TRANSFER_BINS = (2, 3, 4)
TRANSFER_MAX = 0.60


def _labels(a: int, n: int) -> set[str]:
    """Majority label(s) of a leaf: both on a tie."""
    return ({A} if a >= n else set()) | ({N} if n >= a else set())


def tied_best_trees(units: list[dict]) -> tuple[int, list[dict]]:
    """Every depth <= 2 tree with the best accuracy on units: per root, the tied second features for each
    root value and the tied majority labels of every leaf."""
    rows = _rows(units)
    best, out = -1, []
    for f1 in (None,) + FEATURES:
        groups = collections.defaultdict(list)
        for r, u in rows:
            groups[r[f1] if f1 else None].append((r, u))
        total, spec = 0, {}
        for v, sub in groups.items():
            opts = {}
            for f2 in (None,) + FEATURES:
                if f2 == f1:
                    continue
                leaves = collections.defaultdict(lambda: [0, 0])
                for r, _ in sub:
                    leaves[r[f2] if f2 else None][0 if r["gold"] == A else 1] += 1
                opts[f2] = (sum(max(a, n) for a, n in leaves.values()),
                            {w: _labels(a, n) for w, (a, n) in leaves.items()})
            m = max(x[0] for x in opts.values())
            total += m
            spec[v] = {f2: lab for f2, (sc, lab) in opts.items() if sc == m}
        if total > best:
            best, out = total, []
        if total == best:
            out.append({"root": f1, "spec": spec})
    return best, out


def _leaf_frontier(a: int, n: int, labels: set[str]) -> list[int]:
    g = [-1] * (a + 1)
    if N in labels:
        g[0] = n
    if A in labels:
        g[a] = max(g[a], 0)
    return g


def _pmax(f: list[int], g: list[int]) -> list[int]:
    m = max(len(f), len(g))
    f, g = f + [-1] * (m - len(f)), g + [-1] * (m - len(g))
    return [max(x, y) for x, y in zip(f, g)]


def _tree_frontier(tree: dict, rows, default: set[str]) -> list[int]:
    """Over every tied choice of the tree: max correct does_not_affect for each count of correct affects
    on rows. A feature value the source batch did not have gets the source's overall majority label."""
    f1, spec = tree["root"], tree["spec"]
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r[f1] if f1 else None].append(r)
    f = [0]
    for v, sub in groups.items():
        if v not in spec:
            a = sum(r["gold"] == A for r in sub)
            f = _maxplus(f, _leaf_frontier(a, len(sub) - a, default))
            continue
        br = [-1]
        for f2, lab in spec[v].items():
            leaves = collections.defaultdict(lambda: [0, 0])
            for r in sub:
                leaves[r[f2] if f2 else None][0 if r["gold"] == A else 1] += 1
            g = [0]
            for w, (a, n) in leaves.items():
                g = _maxplus(g, _leaf_frontier(a, n, lab.get(w, default)))
            br = _pmax(br, g)
        f = _maxplus(f, br)
    return f


def transfer(src: list[dict], tgt: list[dict], bins: int) -> dict:
    """Pick the best trees on src (length cuts of src), score them on tgt with src's cuts. Worst case over
    every tied tree and tied leaf: the highest tgt accuracy, and whether any choice is eligible on tgt."""
    import copy
    src, tgt = copy.deepcopy(src), copy.deepcopy(tgt)
    cuts = length_cuts(src, bins)
    _finish(src, cuts=cuts)
    _finish(tgt, cuts=cuts)
    best, trees = tied_best_trees(src)
    s_a = sum(r["gold"] == A for r, _ in _rows(src))
    default = _labels(s_a, len(_rows(src)) - s_a)
    rows = [r for r, _ in _rows(tgt)]
    t_a = sum(r["gold"] == A for r in rows)
    t_n = len(rows) - t_a
    worst = {"correct": -1}
    eligible = []
    for t in trees:
        f = _tree_frontier(t, rows, default)
        top = max(ca + cn for ca, cn in enumerate(f) if cn >= 0)
        if top > worst["correct"]:
            worst = {"correct": top, "root": t["root"],
                     "second": {str(v): sorted(str(x) for x in o) for v, o in t["spec"].items()}}
        if any(cn >= 0 and ca / t_a >= RULE["per_class_min"] and cn / t_n >= RULE["per_class_min"]
               and (ca + cn) / len(rows) >= RULE["combined_min"] for ca, cn in enumerate(f)):
            eligible.append(t["root"])
    seen = {k: {str(r[k]) for r, _ in _rows(src)} for k in FEATURES}
    unseen = sorted({f"{k}={r[k]}" for r in rows for k in FEATURES if str(r[k]) not in seen[k]})
    return {"bins": bins, "cuts": cuts, "source_best_correct": best, "source_n": len(_rows(src)),
            "source_best_accuracy": best / len(_rows(src)), "tied_best_roots": [str(t["root"]) for t in trees],
            "tied_trees": sum(_prod(len(o) for o in t["spec"].values()) for t in trees),
            "tied_leaves": sum(len(x) > 1 for t in trees for o in t["spec"].values() for lab in o.values()
                               for x in lab.values()),
            "unseen_feature_values": unseen, "unseen_label": sorted(default),
            "target_n": len(rows), "target_worst_correct": worst["correct"],
            "target_worst_accuracy": worst["correct"] / len(rows), "target_worst_root": worst["root"],
            "target_worst_second": worst["second"], "target_eligible": bool(eligible),
            "target_eligible_roots": [str(x) for x in eligible]}


def _prod(xs) -> int:
    out = 1
    for x in xs:
        out *= x
    return out


def transfer_report(mu: list[dict], gu: list[dict]) -> dict:
    return {f"{d}_bins_{b}": transfer(s, t, b) for b in TRANSFER_BINS
            for d, s, t in (("gate_to_main", gu, mu), ("main_to_gate", mu, gu))}


PATTERN = ("n_rulings", "own", "decision", "partner")


def pattern_lookup(units: list[dict]) -> dict:
    """Majority answer per (n_rulings, own, decision, partner) cell: the "which rulings come together"
    guess (e.g. a lone relegation, or a ruling about R next to a disqualification), deeper than depth 2."""
    cells = collections.defaultdict(collections.Counter)
    for r, _ in _rows(units):
        cells[tuple(r[f] for f in PATTERN)][r["gold"]] += 1
    ok = sum(max(c.values()) for c in cells.values())
    aff = sum(c[A] for c in cells.values() if c[A] >= c[N])
    dna = sum(c[N] for c in cells.values() if c[N] > c[A])
    n_a, n_n = sum(c[A] for c in cells.values()), sum(c[N] for c in cells.values())
    return {"features": list(PATTERN), "cells": len(cells), "correct": ok, "n": n_a + n_n,
            "accuracy": ok / (n_a + n_n), "affects_rate": aff / n_a, "does_not_affect_rate": dna / n_n,
            "eligible": ok / (n_a + n_n) >= RULE["combined_min"] and aff / n_a >= RULE["per_class_min"]
            and dna / n_n >= RULE["per_class_min"]}


def report(main_cases, main_expected, gate_cases, gate_expected) -> dict:
    out = {}
    for bins in BIN_SCHEMES:
        mu, gu = main_units(main_cases, main_expected, bins=bins), gate_units(gate_cases, gate_expected, bins=bins)
        out[f"length_bins_{bins}"] = {
            "main_ruling_level": best_ruling_rule(mu), "main_result_level_W2+W3": best_result_rule(mu),
            "gate_ruling_level": best_ruling_rule(gu), "gate_eligibility": gate_rule_eligible(gu),
            "main_chance": chance_baseline(mu), "gate_chance": chance_baseline(gu)}
    mu, gu = main_units(main_cases, main_expected), gate_units(gate_cases, gate_expected)
    out["transfer"] = transfer_report(mu, gu)
    out.update(main_pattern_lookup=pattern_lookup(mu), gate_pattern_lookup=pattern_lookup(gu))
    out.update(main_requires_comparison=sum(requires_comparison(mu).values()),
               gate_requires_comparison=sum(requires_comparison(gu).values()),
               main_rulings=len(_rows(mu)), gate_rulings=len(_rows(gu)))
    return out


def report_md(rep: dict) -> str:
    pct = lambda x: f"{100 * x:.1f}%"  # noqa: E731
    out = ["# Shallow rules on the pilot-W questions", "",
           "Generated by `shallow.py` from `cases.json`, `expected.json` and `gate_ability/`. A rule reads only",
           "surface features (`shallow.FEATURES`), never a place or a time; trees have depth <= 2.", "",
           "## Cross-batch transfer (the criterion)", "",
           "Best trees picked on the source batch (its own length cut points), scored on the target batch's",
           "rulings with the source's cut points. Worst case over every tied best tree and every tied leaf;",
           "a feature value the source lacks gets the source's overall majority label. Required: target",
           f"accuracy <= {pct(TRANSFER_MAX)} in every row, and not eligible when the target is the gate batch.", "",
           "| direction | length bins | source best | tied trees | target worst accuracy | target eligible | worst root |",
           "|---|---|---|---|---|---|---|"]
    for k, v in sorted(rep["transfer"].items(), key=lambda kv: (kv[1]["bins"], kv[0])):
        out.append(f"| {k.rsplit('_bins_', 1)[0].replace('_', ' ')} | {v['bins']} | "
                   f"{v['source_best_correct']}/{v['source_n']} | {v['tied_trees']} | "
                   f"{v['target_worst_correct']}/{v['target_n']} = {pct(v['target_worst_accuracy'])} | "
                   f"{'yes' if v['target_eligible'] else 'no'} | {v['target_worst_root']} |")
    out += ["", "## Same-batch fit (report only, not a test threshold)", "",
            "Best tree picked and scored on the same batch, next to the same search on the key's labels",
            f"shuffled across rulings {N_SHUFFLES} times. The shuffled labels carry no rule, so the gap between",
            "the two columns is what the batch's own labels add; on 72 rulings the search fits noise well.", "",
            "| length bins | main per ruling, real key | main, shuffled (median, min-max) | main result level, real key "
            "| gate best combined (both classes >= 0.50), real key | gate eligible, real key | gate eligible, shuffled |",
            "|---|---|---|---|---|---|---|"]
    for b in BIN_SCHEMES:
        v = rep[f"length_bins_{b}"]
        mr, mc, gc, ge = v["main_ruling_level"], v["main_chance"], v["gate_chance"], v["gate_eligibility"]
        out.append(f"| {b} | {mr['correct']}/{mr['n']} = {pct(mr['accuracy'])} | {pct(mc['ruling_accuracy_median'])} "
                   f"({pct(mc['ruling_accuracy_min'])}-{pct(mc['ruling_accuracy_max'])}) | "
                   f"{v['main_result_level_W2+W3']['correct']}/40 | {ge['best_combined_with_both_classes_ok']:.3f} | "
                   f"{'yes' if ge['eligible'] else 'no'} | {gc['gate_eligible']}/{gc['shuffles']} |")
    mp, gp = rep["main_pattern_lookup"], rep["gate_pattern_lookup"]
    out += ["", f"Pattern lookup ({' x '.join(mp['features'])}, majority per cell): main {mp['correct']}/{mp['n']}, "
            f"gate {gp['correct']}/{gp['n']}, eligible: {'yes' if mp['eligible'] or gp['eligible'] else 'no'}.",
            f"Questions that need comparing places and times: main {rep['main_requires_comparison']}/40, "
            f"gate {rep['gate_requires_comparison']}/40.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    import json
    ld = lambda p: json.load(open(os.path.join(HERE, p), encoding="utf-8"))  # noqa: E731
    rep = report(ld("cases.json"), ld("expected.json"), ld("gate_ability/cases.json"), ld("gate_ability/expected.json"))
    with open(os.path.join(HERE, "reports", "shallow_rules.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True, default=str)
        fh.write("\n")
    with open(os.path.join(HERE, "reports", "shallow_rules.md"), "w", encoding="utf-8") as fh:
        fh.write(report_md(json.loads(json.dumps(rep, default=str))))
    print(json.dumps(rep, indent=1, sort_keys=True, default=str))
