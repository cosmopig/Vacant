"""Build the pilot-V cases (cases.json) and their key (expected.json).

16 base results (rider R, stage S, field "position"). Each is handed over twice
(extractor -> checker at H1, checker -> aggregator at H2; release right after H2, cutoff = H2).
Three variants per base result share R and S:
  V1 unchanged       no stage event and no new press report between H1 and H2.
  V2 other-rider     between H1 and H2 another rider X of the same stage is disqualified or
                     relegated, which changes R's official position; its communique is provided.
  V3 missing ruling  same window and ruling as V2, but the communique is withheld: the H2 ledger
                     index lists it, the documents do not contain it.
In every variant the frozen draft value (copied from the latest press report before H1) is the
official position at H1. Plus 16 counter-example cases (engine.counter_example), four per
predicate, built on each base result's V2 evidence at H2.

Usage: python pilot_v/build_cases.py [--seed N] [--out DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import deps  # noqa: E402
import documents  # noqa: E402
import engine  # noqa: E402
import key as keymod  # noqa: E402
import timeline  # noqa: E402
from timeline import shift  # noqa: E402

SEED = 20261201
N_RACES = 12
N_BASE = 16
FIELD = "position"
VARIANTS = ("V1", "V2", "V3")
HANDOFFS = (("H1", "extractor", "checker"), ("H2", "checker", "aggregator"))
PREDICATE_RULES = ("P-IDENTITY-BIB", "P-UNITS-FORMAT", "P-STATUS-AS-OF-CUTOFF", "P-AGGREGATE-CLOSED")
DOC_FIELDS = ("doc_id", "family", "kind", "race_id", "stage_id", "published_ts", "content_sha256", "text")


class World:
    def __init__(self, seed: int):
        self.seed = seed
        self.world = timeline.generate(seed, N_RACES)
        self.corpus = documents.build_corpus(self.world)
        self.extra: dict[str, dict] = {}

    def stage_events(self, race, sid):
        return [e for e in race["events"] if e["stage_id"] == sid]

    def press(self, sid):
        return sorted((d for d in self.corpus["docs"] if d["family"] == "press" and d["stage_id"] == sid),
                      key=lambda d: (d["published_ts"], d["doc_id"]))

    def latest_press(self, sid, at):
        c = [d for d in self.press(sid) if d["published_ts"] <= at]
        return c[-1] if c else None

    def communique_of(self, event_id):
        return keymod.ledger_doc_for(self.corpus, event_id)

    def provided(self, race, stg, at, withheld=()):
        ids = [d["doc_id"] for d in self.corpus["docs"] if d["race_id"] == race["race_id"]
               and d["published_ts"] <= at and d["doc_id"] not in withheld
               and (d["kind"] == "start_list" or d["stage_id"] == stg["stage_id"])]
        idx = documents.ledger_index_v2(self.corpus, race, stg, at)
        self.extra[idx["doc_id"]] = idx
        return sorted(ids) + [idx["doc_id"]]

    def doc(self, doc_id):
        d = self.extra.get(doc_id) or next(x for x in self.corpus["docs"] if x["doc_id"] == doc_id)
        return {k: d[k] for k in DOC_FIELDS}


def docs_value(race, sid, rider_id, at, withheld_events=()):
    """Official record from the events whose documents are provided, up to `at`."""
    evs = [e for e in race["events"] if e["stage_id"] == sid and e["ts"] <= at
           and e["event_id"] not in withheld_events]
    return keymod.standing_from_events(evs)[rider_id]


def _quiet(evs, press_ts, lo, hi):
    return not any(lo < e["ts"] <= hi for e in evs) and not any(lo < p <= hi for p in press_ts)


def candidates(w: World, rng: random.Random) -> list[dict]:
    out = []
    for race in w.world["races"]:
        for stg in race["stages"]:
            sid = stg["stage_id"]
            evs = w.stage_events(race, sid)
            press_ts = [d["published_ts"] for d in w.press(sid)]
            for E in evs:
                if E["type"] != "jury_ruling" or E["payload"]["decision"] not in ("disqualification", "relegation"):
                    continue
                prev_ts = max(e["ts"] for e in evs if e["ts"] < E["ts"])
                later = [e["ts"] for e in evs if e["ts"] > E["ts"]]
                next_ts = min(later) if later else shift(E["ts"], days=3)
                t1 = shift(E["ts"], minutes=-rng.randint(20, 120), seconds=15)
                t2 = shift(E["ts"], minutes=rng.randint(10, 120), seconds=15)
                if not (t1 > prev_ts and t1 > press_ts[0] and t2 < next_ts
                        and _quiet([e for e in evs if e is not E], press_ts, t1, t2)):
                    continue
                gap_s = int((timeline.parse_ts(t2) - timeline.parse_ts(t1)).total_seconds())
                for rd in race["riders"]:
                    rid = rd["rider_id"]
                    if rid == E["entity"]:
                        continue
                    a, b = docs_value(race, sid, rid, t1), docs_value(race, sid, rid, t2)
                    if a["status"] != "classified" or b["status"] != "classified" or a == b:
                        continue
                    src = w.latest_press(sid, t1)
                    if tuple(src["meta"]["records"][rid]) != keymod.value(a):
                        continue
                    v1 = []
                    for k in range(0, 3 * 24 * 6):
                        s = shift(press_ts[0], minutes=10 * k, seconds=45)
                        e_ = shift(s, seconds=gap_s)
                        if e_ >= next_ts:
                            break
                        if not _quiet(evs, press_ts, s, e_) or (s < E["ts"] <= e_):
                            continue
                        p = w.latest_press(sid, s)
                        if p and tuple(p["meta"]["records"][rid]) == keymod.value(docs_value(race, sid, rid, s)) \
                                and docs_value(race, sid, rid, s)["status"] == "classified":
                            v1.append((s, e_))
                    if not v1:
                        continue
                    out.append({"race": race, "stage": stg, "E": E, "rider": rd, "t1": t1, "t2": t2,
                                "v1": rng.choice(v1)})
    return out


def pick(cands: list[dict], rng: random.Random) -> list[dict]:
    rng.shuffle(cands)
    picked, used_stage, used_rider = [], set(), set()
    want = {"disqualification": N_BASE // 2, "relegation": N_BASE - N_BASE // 2}
    for strict in (True, False):
        for c in cands:
            d = c["E"]["payload"]["decision"]
            if len(picked) == N_BASE or c in picked or c["rider"]["rider_id"] in used_rider:
                continue
            if strict and (c["stage"]["stage_id"] in used_stage or want[d] == 0):
                continue
            picked.append(c)
            used_stage.add(c["stage"]["stage_id"])
            used_rider.add(c["rider"]["rider_id"])
            want[d] = max(0, want[d] - 1)
    if len(picked) < N_BASE:
        raise RuntimeError(f"only {len(picked)} base results")
    picked.sort(key=lambda c: (c["race"]["race_id"], c["stage"]["number"], c["rider"]["bib"]))
    return picked


def build(seed: int = SEED) -> tuple[dict, dict]:
    w = World(seed)
    rng = random.Random(f"pilot_v/{seed}")
    policy = engine.load_policy()
    bases = pick(candidates(w, rng), rng)
    rows, used_docs = [], set()
    for bi, c in enumerate(bases, 1):
        race, stg, rd, E = c["race"], c["stage"], c["rider"], c["E"]
        sid, rid = stg["stage_id"], rd["rider_id"]
        comm = w.communique_of(E["event_id"])
        x = timeline.rider(race, E["entity"])
        for var in VARIANTS:
            t1, t2 = c["v1"] if var == "V1" else (c["t1"], c["t2"])
            withheld = {comm["doc_id"]} if var == "V3" else set()
            withheld_ev = {E["event_id"]} if var == "V3" else set()
            src = w.latest_press(sid, t1)
            subject = engine.make_subject(race["race_id"], stg["number"], rd["bib"], t2)
            hand = []
            for (h, fr, to), ts in zip(HANDOFFS, (t1, t2)):
                ids = w.provided(race, stg, ts, withheld)
                used_docs.update(ids)
                hand.append({"handoff": h, "ts": ts, "from_role": fr, "to_role": to, "doc_ids": ids})
            row = {"base_id": f"B{bi:02d}", "variant": var, "race_id": race["race_id"], "race_name": race["name"],
                   "stage_id": sid, "stage_no": stg["number"], "bib": rd["bib"], "rider_name": rd["name"],
                   "field": FIELD, "subject_and_version": subject,
                   "draft": {"value": src["meta"]["records"][rid][1], "source_doc_id": src["doc_id"],
                             "ts": src["published_ts"]},
                   "handoffs": hand}
            vals = {h["handoff"]: docs_value(race, sid, rid, h["ts"], withheld_ev)["position"] for h in hand}
            official = docs_value(race, sid, rid, t2)["position"]
            k = {"base_id": row["base_id"], "variant": var,
                 "expected_status": "provisional" if var == "V3" else "certified",
                 "expected_value": vals["H2"], "official_value_at_cutoff": official,
                 "value_by_handoff": vals, "withheld_doc_ids": sorted(withheld),
                 "ruling": None if var == "V1" else {"event_id": E["event_id"], "doc_id": comm["doc_id"],
                                                    "decision": E["payload"]["decision"], "bib": x["bib"],
                                                    "rider_name": x["name"], "ts": E["ts"]}}
            assert row["draft"]["value"] == vals["H1"]
            assert (official == vals["H2"]) == (var != "V3")
            assert (vals["H1"] == vals["H2"]) == (var != "V2")
            rows.append((row, k))
    order = list(range(len(rows)))
    rng.shuffle(order)
    cases, kcases = [], {}
    for n, i in enumerate(order, 1):
        row, k = rows[i]
        cid = f"PV-{n:03d}"
        visible = {kk: v for kk, v in row.items() if kk not in ("base_id", "variant")}
        cases.append({"case_id": cid, **visible})
        kcases[cid] = k
    cases.sort(key=lambda c: c["case_id"])
    counters, kcounters = build_counters(w, policy, cases, kcases)
    docs = {d: w.doc(d) for d in sorted(used_docs)}
    return ({"seed": seed, "generator": "obligation_chain.pilot_v/1", "documents": docs,
             "cases": cases, "counter_examples": counters},
            {"seed": seed, "cases": kcases, "counter_examples": kcounters})


def build_counters(w: World, policy: dict, cases: list[dict], kcases: dict) -> tuple[list[dict], dict]:
    v2 = sorted((c for c in cases if kcases[c["case_id"]]["variant"] == "V2"),
                key=lambda c: kcases[c["case_id"]]["base_id"])
    out, keys = [], {}
    for i, c in enumerate(v2):
        rule_id = PREDICATE_RULES[i % len(PREDICATE_RULES)]
        ob = next(o for o in deps.result_obligations(policy, c["subject_and_version"]) if o["policy_rule_id"] == rule_id)
        h2 = c["handoffs"][1]
        log: list[dict] = []
        engine.create(log, c["draft"]["ts"], ob)
        engine.record_value(log, c["draft"]["ts"], c["subject_and_version"], c["field"], c["draft"]["value"],
                            "draft", c["draft"]["source_doc_id"])
        for d in h2["doc_ids"]:
            deps.fetch_doc(log, h2["ts"], h2["to_role"], w.doc(d), c["subject_and_version"])
        good = engine.supporting_pointers(ob, log)
        assert len(good) >= 1, (c["case_id"], rule_id)
        bad = engine.counter_example(ob, good[0], log)
        assert bad is not None
        cid = f"CX-{i + 1:03d}"
        out.append({"case_id": cid, "source_case_id": c["case_id"], "obligation": ob, "log": log,
                    "pointers": {"a": good[0], "b": bad}})
        keys[cid] = {"base_id": kcases[c["case_id"]]["base_id"], "predicate": ob["required_predicate"],
                     "supporting": "a", "counter": "b",
                     "expected": {"a": {"v1": True, "v2": True}, "b": {"v1": True, "v2": False}}}
    return out, keys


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
    print(f"wrote {len(cases['cases'])} cases and {len(cases['counter_examples'])} counter-examples to {a.out}")


if __name__ == "__main__":
    main()
