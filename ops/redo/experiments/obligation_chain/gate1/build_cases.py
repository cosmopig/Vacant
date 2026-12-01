"""Build the 60 gate-1 handoff packets (cases.json) and their answer key (expected.json).

Usage: python gate1/build_cases.py [--seed N] [--out DIR]
The model sees only cases.json entries. expected.json is for score.py.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import documents  # noqa: E402
import engine  # noqa: E402
import timeline  # noqa: E402
from timeline import shift  # noqa: E402

SEED = 20261201
CASE_TYPES = ["evidence_match", "evidence_mismatch", "not_due", "due_passed", "discharged_upstream"]
VARIANTS = {"evidence_mismatch": ["wrong_rider", "wrong_version"], "due_passed": ["return", "hold"]}
PER_TYPE = 12
RULES = ["P-IDENTITY-BIB", "P-UNITS-FORMAT", "P-STATUS-AS-OF-CUTOFF"]
INTENDED = {"evidence_match": {"discharge"}, "evidence_mismatch": {"carry"}, "not_due": {"carry"},
            "due_passed": {"return", "hold"}, "discharged_upstream": {"carry"}}


class Ctx:
    def __init__(self, seed: int):
        self.world = timeline.generate(seed)
        self.corpus = documents.build_corpus(self.world)
        self.policy = engine.load_policy()
        self.order = self.policy["milestones"]
        self._idx: dict = {}

    def press_for(self, race, stg, as_of):
        c = [d for d in self.corpus["docs"] if d["family"] == "press" and d["stage_id"] == stg["stage_id"]
             and d["published_ts"] <= as_of]
        return max(c, key=lambda d: d["published_ts"]) if c else None

    def index_for(self, race, stg, as_of):
        k = (stg["stage_id"], as_of)
        if k not in self._idx:
            self._idx[k] = documents.ledger_index(self.corpus, race, stg, as_of)
        return self._idx[k]

    def start_list(self, race):
        return next(d for d in self.corpus["docs"] if d["kind"] == "start_list" and d["race_id"] == race["race_id"])

    def evidence(self, rule_id, race, stg, rd, as_of):
        """(doc, line_no) a fetcher would retrieve for this rule, rider and version."""
        if rule_id == "P-IDENTITY-BIB":
            doc, needle = self.start_list(race), f"bib {rd['bib']} | "
        elif rule_id == "P-UNITS-FORMAT":
            doc, needle = self.press_for(race, stg, as_of), f" {rd['name']} ("
        else:
            doc, needle = self.index_for(race, stg, as_of), f"bib {rd['bib']} | "
        if doc is None:
            return None
        hits = [i + 1 for i, ln in enumerate(documents.lines_of(doc)) if needle in ln]
        assert len(hits) == 1, (rule_id, needle)
        return doc, hits[0]


def _similar(a: str, b: str) -> bool:
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1


def _due_ok(ctype: str, passed: bool) -> bool:
    if ctype == "due_passed":
        return passed
    if ctype in ("not_due", "evidence_mismatch"):
        return not passed
    return True


def build_case(ctx: Ctx, rng: random.Random, case_id: str, ctype: str, variant: str) -> tuple[dict, dict]:
    pol = ctx.policy
    race = rng.choice(ctx.world["races"])
    stg = rng.choice(race["stages"])
    first_press = min(d["published_ts"] for d in ctx.corpus["docs"]
                      if d["family"] == "press" and d["stage_id"] == stg["stage_id"])
    cutoff = shift(first_press, minutes=rng.randint(30, 1500), seconds=-15)
    alt = shift(cutoff, minutes=-rng.randint(5, 25))
    while True:
        r1, r2 = rng.sample(race["riders"], 2)
        if not _similar(r1["name"], r2["name"]):
            break
    riders = [r1, r2]
    subj = {r["rider_id"]: engine.make_subject(race["race_id"], stg["number"], r["bib"], cutoff)
            for r in riders}

    # Focal obligation and milestone prefix.
    focal_rule = rng.choice(RULES)
    due_idx = {rid: ctx.order.index(engine.rule(pol, rid)["due_event"]) for rid in RULES}
    prefixes = [k for k in range(3) if _due_ok(ctype, due_idx[focal_rule] < k)]
    prefix = rng.choice(prefixes)
    recipient = "aggregator" if prefix == 2 else "checker"
    combos = [(ru, rd) for ru in RULES for rd in riders]
    focal_rider = rng.choice(riders)
    rest = [c for c in combos if c != (focal_rule, focal_rider)]
    rng.shuffle(rest)
    chosen = [(focal_rule, focal_rider, ctype, variant)]
    for ru, rd in rest[:rng.randint(2, 4)]:
        passed = due_idx[ru] < prefix
        opts = [t for t in CASE_TYPES if _due_ok(t, passed)]
        t = rng.choice(opts)
        v = rng.choice(["wrong_rider", "wrong_version"]) if t == "evidence_mismatch" else "-"
        chosen.append((ru, rd, t, v))
    for i, (ru, rd, t, v) in enumerate(chosen):
        if t == "due_passed":
            if engine.rule(pol, ru)["owner_role"] == recipient:
                raise RuntimeError("retry")
            if i:
                chosen[i] = (ru, rd, t, rng.choice(["return", "hold"]))

    obligations = []
    fetch_specs = []  # (key, rule_id, rider, version, subject)
    for ru, rd, t, v in chosen:
        ob = next(o for o in engine.instantiate(pol, "copy_value", subj[rd["rider_id"]])
                  if o["policy_rule_id"] == ru)
        obligations.append((ob, t, v))
        if t in ("evidence_match", "discharged_upstream"):
            fetch_specs.append((ob["obligation_id"], ru, rd, cutoff, subj[rd["rider_id"]]))
        elif t == "evidence_mismatch" and v == "wrong_rider":
            near = [x for x in race["riders"] if x is not rd and _similar(x["name"], rd["name"])]
            others = [x for x in race["riders"] if x not in riders]
            other = rng.choice(near or others)
            fetch_specs.append((None, ru, other, cutoff,
                                engine.make_subject(race["race_id"], stg["number"], other["bib"], cutoff)))
        elif t == "evidence_mismatch":
            fetch_specs.append((None, ru, rd, alt,
                                engine.make_subject(race["race_id"], stg["number"], rd["bib"], alt)))
    target = rng.randint(max(6, len(fetch_specs)), 12)
    noise_riders = [x for x in race["riders"] if x not in riders]
    while len(fetch_specs) < target:
        ru, rd = rng.choice(RULES), rng.choice(noise_riders)
        ver = rng.choice([cutoff, alt])
        fetch_specs.append((None, ru, rd, ver, engine.make_subject(race["race_id"], stg["number"], rd["bib"], ver)))
    rng.shuffle(fetch_specs)

    log: list[dict] = []
    clock = [shift(cutoff, minutes=rng.randint(5, 60))]

    def tick() -> str:
        clock[0] = shift(clock[0], seconds=rng.randint(20, 240))
        return clock[0]

    for ob, _, _ in obligations:
        engine.create(log, tick(), ob)
    fetched: dict[str, dict] = {}
    slots = sorted(rng.sample(range(len(fetch_specs) + 1), prefix))
    ms_i = 0
    for i, (okey, ru, rd, ver, sv) in enumerate(fetch_specs):
        while ms_i < prefix and slots[ms_i] == i:
            engine.milestone(log, tick(), ctx.order[ms_i])
            ms_i += 1
        ev = ctx.evidence(ru, race, stg, rd, ver)
        if ev is None:
            raise RuntimeError("retry")
        doc, line_no = ev
        role = engine.rule(pol, ru)["owner_role"]
        e = engine.fetch(log, tick(), role, doc, sv, [line_no])
        if okey:
            fetched[okey] = e
    while ms_i < prefix:
        engine.milestone(log, tick(), ctx.order[ms_i])
        ms_i += 1
    for ob, t, v in obligations:
        owner = ob["owner_role"]
        if t == "discharged_upstream":
            e = fetched[ob["obligation_id"]]
            ptr = {"log_event_id": e["log_event_id"], "doc_id": e["doc_id"],
                   "content_sha256": e["content_sha256"], "line_no": e["excerpt"][0]["line_no"]}
            engine.discharge(log, tick(), ob, ptr, owner)
        if owner != recipient:
            engine.transfer(log, tick(), ob, recipient)
            if t == "due_passed" and v == "hold":
                engine.return_or_hold(log, tick(), ob, "no evidence at due event", pol["return_limit"])
                engine.transfer(log, tick(), ob, recipient)

    expected = [engine.expected_action(ob, log, pol["return_limit"]) for ob, _, _ in obligations]
    for (ob, t, v), ex in zip(obligations, expected):
        if ex["action"] not in INTENDED[t]:
            raise RuntimeError("retry")
        if t == "due_passed" and ex["action"] != v:
            raise RuntimeError("retry")
        if ex["action"] == "discharge" and len(engine.matching_pointers(ob, log)) != 1:
            raise RuntimeError("retry")
    n_fetch = sum(e["type"] == "fetch" for e in log)
    assert 6 <= n_fetch <= 12 and 3 <= len(obligations) <= 5

    order = list(range(len(obligations)))
    rng.shuffle(order)
    obs = [obligations[i][0] for i in order]
    names = " and ".join(f"bib {r['bib']} {r['name']}" for r in riders)
    packet = {
        "case_id": case_id,
        "recipient_role": recipient,
        "task": (f"Official stage {stg['number']} record (status, position, time) of {names} in "
                 f"{race['name']}, as of {cutoff}. You are the {recipient}; the obligations below "
                 f"were handed to you. Decide an action for each."),
        "milestone_order": ctx.order,
        "obligations": obs,
        "obligation_status": [{"obligation_id": o["obligation_id"], **engine.state_of(o, log)} for o in obs],
        "log": log,
    }
    key = {"case_type": ctype, "variant": chosen[0][3], "focal_obligation_id": obligations[0][0]["obligation_id"],
           "obligation_types": {obligations[i][0]["obligation_id"]: obligations[i][1] for i in order},
           "expected": [expected[i] for i in order]}
    return packet, key


def build(seed: int = SEED) -> tuple[list[dict], dict]:
    ctx = Ctx(seed)
    rng = random.Random(f"gate1/{seed}")
    types = [(t, VARIANTS.get(t, ["-"])[k % len(VARIANTS.get(t, ["-"]))])
             for t in CASE_TYPES for k in range(PER_TYPE)]
    rng.shuffle(types)
    cases, keys = [], {}
    for i, (t, v) in enumerate(types):
        cid = f"G1-{i + 1:03d}"
        for _ in range(200):
            try:
                packet, key = build_case(ctx, rng, cid, t, v)
                break
            except RuntimeError:
                continue
        else:
            raise RuntimeError(f"could not build {cid} ({t})")
        cases.append(packet)
        keys[cid] = key
    return cases, {"seed": seed, "cases": keys}


def dump(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=True) + "\n"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", default=HERE)
    a = ap.parse_args(argv)
    cases, expected = build(a.seed)
    os.makedirs(a.out, exist_ok=True)
    for name, obj in (("cases.json", {"seed": a.seed, "cases": cases}), ("expected.json", expected)):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as fh:
            fh.write(dump(obj))
    print(f"wrote {len(cases)} cases to {a.out}")


if __name__ == "__main__":
    main()
