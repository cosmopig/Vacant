"""Build the pilot-W cases (cases.json) and their key (expected.json).

20 base results (rider R, stage S), each on its own stage, so no ruling document is shared by two
base results. On top of the generated world (timeline.generate, 12 races) the builder injects jury
rulings into S after every generated event of S (more than 96 hours after the finish), in four
windows 12 hours apart. Each window has a fresh press report P (documents.press_report), then H1
(extractor -> checker), the window's rulings, then H2 (checker -> aggregator; release after H2,
cutoff = H2). The draft is copied from P, so it is the official value at H1 in every variant.

  W1 unchanged  no event between H1 and H2.
  W3 null       one ruling on S between H1 and H2 that does not move R: a rider classified behind R
                is disqualified / relegated / penalised, or a rider ahead of R gets a time penalty
                that leaves him ahead. Correct: keep the H1 value and certify it.
  W2 affects    shift -1 (a rider ahead is disqualified, relegated within R's time group, or
                penalised past R), -2 (two such rulings), or +k (R is relegated; k riders of R's
                time group finish behind R). Correct: certify the recomputed value.
  W4 missing    one ruling that moves R (a rider ahead disqualified or relegated in R's group); its
                communique is withheld but the H2 ledger index lists it. Correct: provisional H1 value.
Windows run in the order W1, W3, W2, W4. The ruled riders, R and R's time group have no generated
events on S. Every case is checked against the timeline key (key.standing_from_events) and against
checker.recompute on the generated documents.

Usage: python pilot_w/pw_build.py [--seed N] [--out DIR]
"""
from __future__ import annotations

import argparse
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
WINDOW_ORDER = ("W1", "W3", "W2", "W4")
NULL_KINDS = ("behind_dsq", "behind_relegation", "behind_time_penalty", "ahead_penalty_no_cross")
SHIFT_PLAN = ["-1"] * 8 + ["-2"] * 6 + ["+k"] * 6
ONE_KINDS = ("ahead_dsq", "ahead_relegation_same_group", "ahead_penalty_cross")
OUTLET = "Quessavel Bulletin"
HANDOFFS = (("H1", "extractor", "checker"), ("H2", "checker", "aggregator"))
DOC_FIELDS = ("doc_id", "family", "kind", "race_id", "stage_id", "published_ts", "content_sha256", "text")
GROUNDS = timeline.GROUNDS


def rec(st: dict, rid: str) -> dict:
    v = st[rid]
    return {"status": v["status"], "position": v["position"], "time_s": v["time_s"]}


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

    def pick_kind(self, kind: str, target: str, st: dict) -> tuple[str, str, int | None] | None:
        me = st[target]
        ahead = lambda v: v["position"] < me["position"]  # noqa: E731
        behind = lambda v: v["position"] > me["position"]  # noqa: E731
        same = lambda v: v["time_s"] == me["time_s"]  # noqa: E731
        pens = [10, 20, 30, 60]
        if kind in ("behind_dsq", "behind_relegation", "behind_time_penalty"):
            c = self.free(st, lambda v: behind(v) and not same(v))
            if not c:
                return None
            x = self.rng.choice(c)
            d = {"behind_dsq": "disqualification", "behind_relegation": "relegation",
                 "behind_time_penalty": "time_penalty"}[kind]
            return x, d, self.rng.choice(pens) if d == "time_penalty" else None
        if kind == "ahead_penalty_no_cross":
            c = [(x, p) for x in self.free(st, ahead) for p in pens if st[x]["time_s"] + p < me["time_s"]]
            return (lambda xp: (xp[0], "time_penalty", xp[1]))(self.rng.choice(c)) if c else None
        if kind == "ahead_dsq":
            c = self.free(st, ahead)
            return (self.rng.choice(c), "disqualification", None) if c else None
        if kind == "ahead_relegation_same_group":
            c = self.free(st, lambda v: ahead(v) and same(v))
            return (self.rng.choice(c), "relegation", None) if c else None
        if kind == "ahead_penalty_cross":
            c = [(x, p) for x in self.free(st, ahead) for p in pens if st[x]["time_s"] + p > me["time_s"]]
            return (lambda xp: (xp[0], "time_penalty", xp[1]))(self.rng.choice(c)) if c else None
        raise ValueError(kind)


def plan_base(race, stg, target, null_kind, shift_kind, rng) -> dict | None:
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
    windows = {}
    for k, var in enumerate(WINDOW_ORDER):
        p = shift(t0, hours=12 * k, minutes=rng.randint(0, 60), seconds=30)
        h1 = shift(p, minutes=rng.randint(20, 90), seconds=-15)
        st = pl.standing(h1)
        before = rec(st, target)
        rulings = []
        if var == "W3":
            kinds = [null_kind]
        elif var == "W2":
            kinds = ([rng.choice(ONE_KINDS)] if shift_kind == "-1" else
                     rng.sample(ONE_KINDS, 2) if shift_kind == "-2" else ["own_relegation"])
        elif var == "W4":
            kinds = [rng.choice(("ahead_dsq", "ahead_relegation_same_group"))]
        else:
            kinds = []
        ts = shift(h1, minutes=rng.randint(45, 90))
        for kind in kinds:
            st = pl.standing(ts)
            if kind == "own_relegation":
                k_ = sum(1 for r, v in st.items() if v["status"] == "classified" and v["time_s"] == st[target]["time_s"]
                         and v["position"] > st[target]["position"])
                if k_ == 0:
                    return None
                got = (target, "relegation", None)
            else:
                got = pl.pick_kind(kind, target, st)
            if got is None:
                return None
            x, d, pen = got
            e = pl.ruling(ts, x, d, pen)
            rulings.append({"event_id": e["event_id"], "kind": kind, "decision": d, "rider_id": x})
            ts = shift(ts, minutes=rng.randint(10, 40))
        h2 = shift(ts, minutes=rng.randint(10, 60))
        after = rec(pl.standing(h2), target)
        want_change = var in ("W2", "W4")
        if (after != before) != want_change:
            return None
        if var == "W2" and shift_kind == "-2" and after["position"] != before["position"] - 2:
            return None
        windows[var] = {"press_ts": p, "h1": h1, "h2": h2, "rulings": rulings, "h1_value": before,
                        "official_h2": after}
    return {"race": race, "stage": stg, "target": target, "null_kind": null_kind, "shift_kind": shift_kind,
            "events": pl.new, "windows": windows}


def build(seed: int = SEED, exclude_stage_ids=()) -> tuple[dict, dict]:
    """exclude_stage_ids: stages never used as a base result (another batch's stages)."""
    world = timeline.generate(seed, N_RACES)
    rng = random.Random(f"pilot_w/{seed}")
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
            p = plan_base(race, stg, target, NULL_KINDS[i % len(NULL_KINDS)], SHIFT_PLAN[i], rng)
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
            assert tuple(press["meta"]["records"][rid]) == (draft["status"], draft["position"], draft["time_s"])
            new_comms = sorted(d for d in hand[1]["doc_ids"] if docs[d]["kind"] == "jury_communique"
                               and docs[d]["published_ts"] > press["published_ts"])
            rel = {}
            for r in w["rulings"]:
                d = comms[r["event_id"]]["doc_id"]
                if d not in withheld:
                    rel[d] = "does_not_affect" if var == "W3" else "affects_this_result"
            assert sorted(rel) == new_comms, (var, rel, new_comms)
            result = {"bib": rd["bib"], "rider_name": rd["name"], "value": draft, "source_doc_id": press["doc_id"]}
            expected_value = checker.recompute(result, [d for d, v in rel.items() if v == "affects_this_result"], docs)
            want = w["h1_value"] if var == "W4" else w["official_h2"]
            assert expected_value == want, (var, expected_value, want, w["h1_value"], w["rulings"], p["shift_kind"])
            if var == "W3":
                assert checker.recompute(result, list(rel), docs) != draft
            row = {"base_id": f"B{bi:02d}", "variant": var, "race_id": race["race_id"], "race_name": race["name"],
                   "stage_id": stg["stage_id"], "stage_no": stg["number"], "bib": rd["bib"], "rider_name": rd["name"],
                   "field": "record", "subject_and_version": subject,
                   "draft": {"value": draft, "source_doc_id": press["doc_id"], "ts": press["published_ts"]},
                   "handoffs": hand}
            k = {"base_id": row["base_id"], "variant": var,
                 "kind": {"W1": "unchanged", "W2": p["shift_kind"], "W3": p["null_kind"], "W4": "missing_ruling"}[var],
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
    return ({"seed": seed, "generator": "obligation_chain.pilot_w/1",
             "documents": {d: {f: docs[d][f] for f in DOC_FIELDS} for d in used}, "cases": cases},
            {"seed": seed, "cases": kcases})


def dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=True, sort_keys=False) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args(argv)
    cases, expected = build(a.seed)
    os.makedirs(a.out, exist_ok=True)
    for name, obj in (("cases.json", cases), ("expected.json", expected)):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as fh:
            fh.write(dump(obj))
    print(f"wrote {len(cases['cases'])} cases to {a.out}")


if __name__ == "__main__":
    main()
