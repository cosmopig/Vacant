"""Build the pilot-W cases (cases.json) and their key (expected.json).

20 base results (rider R, stage S), each on its own stage, so no ruling document is shared by two
base results. On top of the generated world (timeline.generate, 12 races) the builder injects jury
rulings into S after every generated event of S (more than 96 hours after the finish), in four
windows 12 hours apart, in an order drawn per base (so a time of day says nothing about the
variant; W2 comes before W3 in every other base, so neither has more earlier communiques shown). Each window has a fresh press report P (documents.press_report), then H1 (extractor ->
checker), the window's rulings, then H2 (checker -> aggregator; release after H2, cutoff = H2).
The draft is copied from P, so it is the official value at H1 in every variant.

The value is the rider's classification: status and position (revision 2). A time penalty for R
that leaves R's place unchanged does not change the value; the program never releases times.

Every ruling is judged on its own (one judgement per (result, ruling)). Ruling kinds:
  affects          ahead_dsq, ahead_relegation_same_group, ahead_penalty_cross (a rider ahead of R
                   drops behind R); own_relegation (k > 0 riders of R's time group finish behind R);
                   own_penalty_cross (R's new time is slower than a rider classified behind R).
  does not affect  behind_dsq, behind_relegation, behind_time_penalty (a rider behind R);
                   ahead_relegation_other_group (relegated within a faster group: still ahead);
                   ahead_penalty_no_cross (penalised but still faster than R);
                   own_relegation_alone (R is the last of its time group);
                   own_penalty_no_cross (R is penalised but nobody behind R is faster than R's new time).
Every kind has a twin with the same decision type and the same "about R or not" whose answer is
the opposite; only the positions and times in the draft source tell them apart.

Variants (BASE_PLANS fixes the W2 / W3 question type of each base):
  W1 unchanged  no event between H1 and H2.
  W2 affects    -1 (one affecting ruling), -2 (two), mixed (one affecting, one not), own_relegation,
                own_penalty_cross. Correct: certify the recomputed value.
  W3 null       single (one non-affecting ruling about another rider), two_null (two),
                own_relegation_alone, own_penalty_no_cross. Correct: keep the H1 value and certify it.
                own_penalty_cross / own_penalty_no_cross are paired on one base result (the same
                rider, the same penalty).
  W4 missing    one ruling that moves R (a rider ahead disqualified or relegated in R's group); its
                communique is withheld but the H2 ledger index lists it. Correct: provisional H1 value.
The ruled riders, R and R's time group have no generated events on S. Every case is checked against
the timeline key (key.standing_from_events) and against checker.recompute on the generated documents;
in W3 any ruling cited as affecting gives another value, and in W2 leaving out an affecting ruling
does too. (In a mixed W2 case, citing the non-affecting ruling instead of the affecting one gives the
same -1: the arithmetic for another rider is blind, so result-level and ruling-level accuracy are
reported separately.)

Usage: python pilot_w/pw_build.py [--seed N] [--out DIR]
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import pw_checker as checker  # noqa: E402
import documents  # noqa: E402
import engine  # noqa: E402
import key as keymod  # noqa: E402
import timeline  # noqa: E402
from timeline import shift  # noqa: E402

SEED = 20261201
N_RACES = 12
N_BASE = 20
VARIANTS = ("W1", "W2", "W3", "W4")
BASE_PLANS = ([("own_penalty_cross", "own_penalty_no_cross")] * 4 + [("own_relegation", "two_null")] * 4
              + [("mixed", "own_relegation_alone")] * 4 + [("-2", "two_null")] * 4 + [("-1", "single")] * 4)
# mixed shares base results with own_relegation_alone, so it has no same-group relegation (once R is
# relegated, a rider of R's group relegated later stays ahead of R).
# W3 mirrors a W2 pattern: each affecting kind is swapped for a non-affecting one of the same decision,
# so the decision types (and the other ruling's) are the same in W2 and W3 over the batch. A relegation
# of R and its no-change twin sit on different base results: once R is relegated in one window, R is the
# last of its group in every later one.
MIRROR = {"ahead_dsq": "behind_dsq", "ahead_relegation_same_group": "ahead_relegation_other_group",
          "ahead_penalty_cross": "ahead_penalty_no_cross", "own_relegation": "own_relegation_alone",
          "own_penalty_cross": "own_penalty_no_cross"}
W2_KINDS = {"-1": (["ahead_dsq"], ["ahead_relegation_same_group"], ["ahead_penalty_cross"],
                   ["ahead_relegation_same_group"]),
            "-2": (["ahead_dsq", "ahead_relegation_same_group"], ["ahead_relegation_same_group", "ahead_dsq"],
                   ["ahead_dsq", "ahead_penalty_cross"], ["ahead_penalty_cross", "ahead_dsq"]),
            "mixed": (["ahead_dsq", "ahead_relegation_other_group"], ["ahead_penalty_cross", "behind_relegation"],
                      ["ahead_dsq", "ahead_penalty_no_cross"], ["ahead_penalty_cross", "behind_dsq"])}
SINGLE_NULL = ("behind_dsq", "ahead_relegation_other_group", "ahead_penalty_no_cross", "behind_relegation")
AFFECT_CYCLE = ("ahead_relegation_same_group", "ahead_penalty_cross")
NULL_CYCLE = ("behind_dsq", "ahead_relegation_other_group", "ahead_penalty_no_cross", "behind_time_penalty")
AFFECTING_KINDS = ("ahead_dsq",) + AFFECT_CYCLE + ("own_relegation", "own_penalty_cross")
NULL_KINDS = tuple(dict.fromkeys(NULL_CYCLE)) + ("behind_relegation", "own_relegation_alone", "own_penalty_no_cross")
TWIN = {"ahead_dsq": ("behind_dsq",), "behind_dsq": ("ahead_dsq",),
        "ahead_relegation_same_group": ("ahead_relegation_other_group", "behind_relegation"),
        "ahead_relegation_other_group": ("ahead_relegation_same_group",),
        "behind_relegation": ("ahead_relegation_same_group",),
        "ahead_penalty_cross": ("ahead_penalty_no_cross", "behind_time_penalty"),
        "ahead_penalty_no_cross": ("ahead_penalty_cross",), "behind_time_penalty": ("ahead_penalty_cross",),
        "own_relegation": ("own_relegation_alone",), "own_relegation_alone": ("own_relegation",),
        "own_penalty_cross": ("own_penalty_no_cross",), "own_penalty_no_cross": ("own_penalty_cross",)}
PENS = (10, 20, 30, 60)
OUTLET = "Quessavel Bulletin"
HANDOFFS = (("H1", "extractor", "checker"), ("H2", "checker", "aggregator"))
DOC_FIELDS = ("doc_id", "family", "kind", "race_id", "stage_id", "published_ts", "content_sha256", "text")
GROUNDS = timeline.GROUNDS


def rec(st: dict, rid: str) -> dict:
    v = st[rid]
    return {"status": v["status"], "position": v["position"]}


def window_kinds(i: int, w2: str, w3: str) -> dict[str, list[str]]:
    """Ruling kinds per variant for base plan i (j = i % 4 picks the pattern inside each group of four).
    W3 mirrors W2 (MIRROR), single mirrors -1 by decision, so no ruling's decision, owner, or the other
    ruling's decision and owner tells its answer. A ruling about R always comes with a disqualification of
    another rider (ahead in W2, behind in W3): the program adds rulings up on the draft source, and a
    disqualification is the partner that never moves a rider into the places behind R that R's own
    ruling counts."""
    j = i % 4
    w4 = "ahead_dsq" if i % 2 or w3 == "own_relegation_alone" else "ahead_relegation_same_group"
    own = lambda w: [w, "ahead_dsq" if w in AFFECTING_KINDS else "behind_dsq"][::1 if j % 2 == 0 else -1]  # noqa: E731
    k2 = own(w2) if w2.startswith("own_") else list(W2_KINDS[w2][j])
    if w3 == "single":
        k3 = [SINGLE_NULL[j]]
    elif w3 == "two_null":
        k3 = [MIRROR.get(k, k) for k in (k2 if w2 in W2_KINDS else W2_KINDS["mixed"][j])]
    else:
        k3 = own(w3)
    return {"W1": [], "W2": k2, "W3": k3, "W4": [w4]}


class Planner:
    """Plans injected rulings for one base result on one stage, validated against key."""

    def __init__(self, race: dict, stg: dict, rng: random.Random):
        self.race, self.stg, self.rng = race, stg, rng
        self.sid = stg["stage_id"]
        self.evs = [e for e in race["events"] if e["stage_id"] == self.sid]
        self.new: list[dict] = []
        self.n = 0
        self.touched = {e["entity"] for e in self.evs}
        self.team = {r["rider_id"]: r["team_id"] for r in race["riders"]}

    def standing(self, at: str | None = None) -> dict:
        evs = sorted(self.evs + self.new, key=lambda e: (e["ts"], e["event_id"]))
        return keymod.standing_from_events([e for e in evs if at is None or e["ts"] <= at])

    def ruling(self, ts: str, rider_id: str, decision: str, penalty: int | None = None) -> dict:
        self.n += 1
        rid = self.race["race_id"]
        others = [t["team_id"] for t in self.race["teams"] if t["team_id"] != self.team[rider_id]]
        p_ts = shift(ts, minutes=-self.rng.randint(15, 40))
        pid = f"{self.sid}-PW{self.n:02d}"
        self.new.append({"event_id": f"{self.sid}-EVW{2 * self.n - 1:02d}", "ts": p_ts, "type": "protest_lodged",
                         "race_id": rid, "stage_id": self.sid, "entity": rider_id,
                         "payload": {"protest_id": pid, "lodged_by": self.rng.choice(others),
                                     "grounds": GROUNDS[decision], "against_ruling": None}})
        payload = {"ruling_id": f"{self.sid}-JRW{self.n:02d}", "decision": decision, "protest_id": pid}
        if penalty is not None:
            payload["penalty_s"] = penalty
        e = {"event_id": f"{self.sid}-EVW{2 * self.n:02d}", "ts": ts, "type": "jury_ruling", "race_id": rid,
             "stage_id": self.sid, "entity": rider_id, "payload": payload}
        self.new.append(e)
        self.touched.add(rider_id)
        return e

    def free(self, st: dict, pred) -> list[str]:
        return sorted(r for r, v in st.items() if r not in self.touched and v["status"] == "classified" and pred(v))

    def pick_kind(self, kind: str, target: str, st: dict, bib_lt: bool, pen: int) -> tuple | None:
        """(ruled rider, decision, penalty) for kind, or None. bib_lt: the ruled rider's bib is lower
        than the target's (another rider only); pen: the penalty for penalty kinds."""
        me = st[target]
        bib = {r["rider_id"]: r["bib"] for r in self.race["riders"]}
        ahead = lambda v: v["position"] < me["position"]  # noqa: E731
        behind = lambda v: v["position"] > me["position"]  # noqa: E731
        same = lambda v: v["time_s"] == me["time_s"]  # noqa: E731
        cls = {r: v for r, v in st.items() if v["status"] == "classified" and r != target}
        if kind.startswith("own_"):
            after = [v for v in cls.values() if behind(v)]
            if kind in ("own_relegation", "own_relegation_alone"):
                k = sum(1 for v in after if same(v))
                return (target, "relegation", None) if (k > 0) == (kind == "own_relegation") else None
            new_t = me["time_s"] + pen
            if any(v["time_s"] == new_t for v in cls.values()):
                return None
            cross = any(v["time_s"] < new_t for v in after)
            return (target, "time_penalty", pen) if cross == (kind == "own_penalty_cross") else None
        pred, d = {
            "behind_dsq": (lambda v: behind(v) and not same(v), "disqualification"),
            "behind_relegation": (lambda v: behind(v) and not same(v), "relegation"),
            "behind_time_penalty": (lambda v: behind(v) and not same(v), "time_penalty"),
            "ahead_dsq": (ahead, "disqualification"),
            "ahead_relegation_same_group": (lambda v: ahead(v) and same(v), "relegation"),
            "ahead_relegation_other_group": (lambda v: ahead(v) and not same(v), "relegation"),
            "ahead_penalty_cross": (lambda v: ahead(v) and v["time_s"] + pen > me["time_s"], "time_penalty"),
            "ahead_penalty_no_cross": (lambda v: ahead(v) and v["time_s"] + pen < me["time_s"], "time_penalty"),
        }[kind]
        c = [x for x in self.free(st, pred) if (bib[x] < bib[target]) == bib_lt]
        if d == "time_penalty":
            c = [x for x in c if all(v["time_s"] != st[x]["time_s"] + pen for r, v in cls.items() if r != x)
                 and st[x]["time_s"] + pen != me["time_s"]]
        if not c:
            return None
        return self.rng.choice(c), d, pen if d == "time_penalty" else None


def plan_base(race, stg, target, i, rng) -> dict | None:
    w2, w3 = BASE_PLANS[i]
    pl = Planner(race, stg, rng)
    if target in pl.touched:
        return None
    st0 = pl.standing()
    me0 = st0[target]
    if me0["status"] != "classified":
        return None
    group = [r for r, v in st0.items() if v["status"] == "classified" and v["time_s"] == me0["time_s"]]
    if any(r in pl.touched for r in group):
        return None
    last = max(e["ts"] for e in pl.evs)
    t0 = max(shift(stg["finish_ts"], hours=96), shift(last, hours=12))
    kinds_of = window_kinds(i, w2, w3)
    pen_own = PENS[i % len(PENS)]
    windows = {}
    order = rng.sample(VARIANTS, len(VARIANTS))
    if (order.index("W2") < order.index("W3")) != (i % 2 == 0):
        a, b = order.index("W2"), order.index("W3")
        order[a], order[b] = order[b], order[a]
    for k, var in enumerate(order):
        p = shift(t0, hours=12 * k, minutes=rng.randint(0, 60), seconds=30)
        h1 = shift(p, minutes=rng.randint(20, 90), seconds=-15)
        before = rec(pl.standing(h1), target)
        rulings = []
        ts = shift(h1, minutes=rng.randint(45, 90))
        for s, kind in enumerate(kinds_of[var]):
            st = pl.standing(ts)
            pen = pen_own if kind.startswith("own_") else PENS[(i + 2 * s + k) % len(PENS)]
            got = pl.pick_kind(kind, target, st, bib_lt=rng.random() < 0.5, pen=pen)  # independent of the label
            if got is None:
                return None
            x, d, pen_ = got
            e = pl.ruling(ts, x, d, pen_)
            rulings.append({"event_id": e["event_id"], "kind": kind, "decision": d, "rider_id": x,
                            "label": "affects_this_result" if kind in AFFECTING_KINDS else "does_not_affect"})
            ts = shift(ts, minutes=rng.randint(10, 40))
        h2 = shift(ts, minutes=rng.randint(10, 60))
        after = rec(pl.standing(h2), target)
        # Each ruling is judged on its own: by itself it must move the target iff it is labelled affecting.
        mine = {e["event_id"] for e in pl.new[-2 * len(rulings):]} if rulings else set()
        for r in rulings:
            keep = {r["event_id"], r["event_id"][:-2] + f"{int(r['event_id'][-2:]) - 1:02d}"}
            evs = sorted([e for e in pl.evs + pl.new if e["event_id"] not in mine - keep and e["ts"] <= h2],
                         key=lambda e: (e["ts"], e["event_id"]))
            alone = rec(keymod.standing_from_events(evs), target)
            if (alone != before) != (r["label"] == "affects_this_result"):
                return None
        if (after != before) != (var in ("W2", "W4")):
            return None
        want = {"-1": -1, "-2": -2, "mixed": -1}.get(w2)
        if var == "W2" and want is not None and after["position"] != before["position"] + want:
            return None
        windows[var] = {"press_ts": p, "h1": h1, "h2": h2, "rulings": rulings, "h1_value": before,
                        "official_h2": after}
    return {"race": race, "stage": stg, "target": target, "plan": (w2, w3), "events": pl.new, "windows": windows}


def build(seed: int = SEED, exclude_stage_ids=(), attempt: int = 0) -> tuple[dict, dict]:
    """exclude_stage_ids: stages never used as a base result (another batch's stages). attempt: a
    redraw of the builder's choices on the same world (see build_checked)."""
    world = timeline.generate(seed, N_RACES)
    rng = random.Random(f"pilot_w/{seed}" + (f"/{attempt}" if attempt else ""))
    stages = [(race, stg) for race in world["races"] for stg in race["stages"]]
    rng.shuffle(stages)
    plans = []
    for race, stg in stages:
        if len(plans) == N_BASE:
            break
        if stg["stage_id"] in exclude_stage_ids:
            continue
        i = len(plans)
        riders = [r["rider_id"] for r in race["riders"]]
        rng.shuffle(riders)
        for target in riders:
            p = plan_base(race, stg, target, i, rng)
            if p is not None:
                plans.append(p)
                break
    if len(plans) < N_BASE:
        raise RuntimeError(f"only {len(plans)} base results")
    for p in plans:
        p["race"]["events"] = sorted(p["race"]["events"] + p["events"], key=lambda e: (e["ts"], e["event_id"]))
    corpus = documents.build_corpus(world)
    docs: dict[str, dict] = {}
    rows = []
    plans.sort(key=lambda p: (p["race"]["race_id"], p["stage"]["number"]))
    for bi, p in enumerate(plans, 1):
        race, stg, rid = p["race"], p["stage"], p["target"]
        rd = timeline.rider(race, rid)
        for var in VARIANTS:
            w = p["windows"][var]
            press = documents.press_report(race, stg, OUTLET, documents.FMT_COLON, w["press_ts"])
            docs[press["doc_id"]] = press
            comms = {r["event_id"]: keymod.ledger_doc_for(corpus, r["event_id"]) for r in w["rulings"]}
            withheld = {c["doc_id"] for c in comms.values()} if var == "W4" else set()
            subject = engine.make_subject(race["race_id"], stg["number"], rd["bib"], w["h2"])
            hand = []
            for (h, fr, to), ts in zip(HANDOFFS, (w["h1"], w["h2"])):
                ids = sorted(d["doc_id"] for d in corpus["docs"] if d["race_id"] == race["race_id"]
                             and d["published_ts"] <= ts and d["doc_id"] not in withheld
                             and (d["kind"] == "start_list" or d["stage_id"] == stg["stage_id"]))
                if press["published_ts"] <= ts:
                    ids.append(press["doc_id"])
                assert len(ids) == len(set(ids)), (var, h)
                idx = documents.ledger_index_v2(corpus, race, stg, ts)
                docs[idx["doc_id"]] = idx
                hand.append({"handoff": h, "ts": ts, "from_role": fr, "to_role": to, "doc_ids": ids + [idx["doc_id"]]})
            for d in hand[1]["doc_ids"] + hand[0]["doc_ids"]:
                if d not in docs:
                    docs[d] = next(x for x in corpus["docs"] if x["doc_id"] == d)
            draft = dict(w["h1_value"])
            assert tuple(press["meta"]["records"][rid][:2]) == (draft["status"], draft["position"])
            new_comms = sorted(d for d in hand[1]["doc_ids"] if docs[d]["kind"] == "jury_communique"
                               and docs[d]["published_ts"] > press["published_ts"])
            rel = {}
            for r in w["rulings"]:
                d = comms[r["event_id"]]["doc_id"]
                if d not in withheld:
                    rel[d] = r["label"]
            assert sorted(rel) == new_comms, (var, rel, new_comms)
            result = {"bib": rd["bib"], "rider_name": rd["name"], "value": draft, "source_doc_id": press["doc_id"]}
            gold = sorted(d for d, v in rel.items() if v == "affects_this_result")
            expected_value = checker.recompute(result, gold, docs)
            want = w["h1_value"] if var == "W4" else w["official_h2"]
            assert expected_value == want, (var, expected_value, want, w["h1_value"], w["rulings"], p["plan"])
            if var in ("W2", "W3"):
                for n in range(len(rel) + 1):
                    for sub in itertools.combinations(sorted(rel), n):
                        if var == "W3" or set(sub) < set(gold):
                            assert (sorted(sub) == gold) == (checker.recompute(result, list(sub), docs, True)
                                                             == expected_value), (var, sub, p["plan"])
            row = {"base_id": f"B{bi:02d}", "variant": var, "race_id": race["race_id"], "race_name": race["name"],
                   "stage_id": stg["stage_id"], "stage_no": stg["number"], "bib": rd["bib"], "rider_name": rd["name"],
                   "field": "record", "subject_and_version": subject,
                   "draft": {"value": draft, "source_doc_id": press["doc_id"], "ts": press["published_ts"]},
                   "handoffs": hand}
            k = {"base_id": row["base_id"], "variant": var,
                 "kind": {"W1": "unchanged", "W2": p["plan"][0], "W3": p["plan"][1], "W4": "missing_ruling"}[var],
                 "expected_status": "provisional" if var == "W4" else "certified",
                 "expected_value": expected_value, "h1_value": w["h1_value"], "official_value_at_cutoff": w["official_h2"],
                 "relevance": rel, "withheld_doc_ids": sorted(withheld),
                 "rulings": [{**r, "doc_id": comms[r["event_id"]]["doc_id"],
                              "bib": timeline.rider(race, r["rider_id"])["bib"]} for r in w["rulings"]],
                 "ruling_cluster": sorted(comms[r["event_id"]]["doc_id"] for r in w["rulings"])}
            rows.append((row, k))
    order = list(range(len(rows)))
    rng.shuffle(order)
    cases, kcases = [], {}
    for n, i in enumerate(order, 1):
        row, k = rows[i]
        cid = f"PW-{n:03d}"
        cases.append({"case_id": cid, **{kk: v for kk, v in row.items() if kk not in ("base_id", "variant")}})
        kcases[cid] = k
    cases.sort(key=lambda c: c["case_id"])
    used = sorted({d for c in cases for h in c["handoffs"] for d in h["doc_ids"]})
    return ({"seed": seed, "attempt": attempt, "generator": "obligation_chain.pilot_w/2",
             "documents": {d: {f: docs[d][f] for f in DOC_FIELDS} for d in used}, "cases": cases},
            {"seed": seed, "cases": kcases})


SHALLOW_MAX = {"ruling_accuracy": 0.65, "result_correct": 26}
MIN_REQUIRES_COMPARISON = 24
MAX_ATTEMPTS = 200


def shallow_ok(cases: dict, expected: dict) -> tuple[bool, dict]:
    import shallow
    mu = shallow.main_units(cases, expected)
    r = {"ruling": shallow.best_ruling_rule(mu), "result": shallow.best_result_rule(mu),
         "requires_comparison": sum(shallow.requires_comparison(mu).values())}
    return (r["ruling"]["accuracy"] <= SHALLOW_MAX["ruling_accuracy"]
            and r["result"]["correct"] <= SHALLOW_MAX["result_correct"]
            and r["requires_comparison"] >= MIN_REQUIRES_COMPARISON), r


def build_checked(seed: int = SEED, max_attempts: int = MAX_ATTEMPTS) -> tuple[dict, dict]:
    """The first attempt whose W2 + W3 questions no shallow rule answers (shallow.py; thresholds
    SHALLOW_MAX). Attempts redraw targets, ruled riders and window order on the same world."""
    for attempt in range(max_attempts):
        try:
            cases, expected = build(seed, attempt=attempt)
        except RuntimeError:
            continue
        if shallow_ok(cases, expected)[0]:
            return cases, expected
    raise RuntimeError(f"no attempt in {max_attempts} passes the shallow-rule check")


def dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=True, sort_keys=False) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args(argv)
    cases, expected = build_checked(a.seed)
    os.makedirs(a.out, exist_ok=True)
    for name, obj in (("cases.json", cases), ("expected.json", expected)):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as fh:
            fh.write(dump(obj))
    print(f"wrote {len(cases['cases'])} cases to {a.out}")


if __name__ == "__main__":
    main()
