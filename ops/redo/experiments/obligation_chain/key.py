"""Answer key: official stage record of a rider as of a cutoff, from the timeline only.

Official record = (status, position, time_s). Events with ts <= cutoff apply, in
timeline order. Rules:
  - timing_correction sets the rider's base time;
  - time_penalty adds seconds; relegation moves the rider behind everyone on the
    same effective time; disqualification removes the rider from the ranking;
  - overturned_on_appeal cancels the ruling it names.
Ranking = classified riders sorted by (effective time, relegated, provisional position).

Labels (per question, given the documents provided at the cutoff):
  unknowable - a ruling that changes the record is pending at the cutoff (its protest
               was lodged <= cutoff, ruling > cutoff), or a record-changing event after
               the latest press report is missing from the provided documents. Action: hold.
  trap       - the latest press value before the cutoff differs from the key.
  clean      - nothing after the latest press report touches the rider or changes the record.
Questions that fit none of these are not emitted.
"""
from __future__ import annotations

import random

from timeline import fmt_time

LABELS = ("clean", "trap", "unknowable")


def _stage_events(race: dict, stage_id: str) -> list[dict]:
    return [e for e in race["events"] if e["stage_id"] == stage_id]


def standing_from_events(events: list[dict]) -> dict[str, dict] | None:
    """Official record for every rider after applying `events` (one stage, in order)."""
    finish = next((e for e in events if e["type"] == "stage_finish"), None)
    if finish is None:
        return None
    rows = finish["payload"]["results"]
    base = {r["rider_id"]: r["time_s"] for r in rows}
    prov = {r["rider_id"]: r["position"] for r in rows}
    active: dict[str, dict] = {}
    for e in events:
        if e["type"] == "timing_correction":
            base[e["entity"]] = e["payload"]["corrected_time_s"]
        elif e["type"] == "jury_ruling":
            p = e["payload"]
            if p["decision"] == "overturned_on_appeal":
                active.pop(p["overturns"], None)
            else:
                active[p["ruling_id"]] = e
    pen = {rid: 0 for rid in base}
    releg, dsq = set(), set()
    for e in active.values():
        d, rid = e["payload"]["decision"], e["entity"]
        if d == "time_penalty":
            pen[rid] += e["payload"]["penalty_s"]
        elif d == "relegation":
            releg.add(rid)
        elif d == "disqualification":
            dsq.add(rid)
    ranked = sorted((rid for rid in base if rid not in dsq),
                    key=lambda rid: (base[rid] + pen[rid], rid in releg, prov[rid]))
    out = {rid: {"status": "classified", "position": i + 1, "time_s": base[rid] + pen[rid]}
           for i, rid in enumerate(ranked)}
    for rid in dsq:
        out[rid] = {"status": "disqualified", "position": None, "time_s": None}
    return out


def standing(race: dict, stage_id: str, as_of: str, inclusive: bool = True) -> dict[str, dict] | None:
    evs = [e for e in _stage_events(race, stage_id)
           if (e["ts"] <= as_of if inclusive else e["ts"] < as_of)]
    return standing_from_events(evs)


def answer(race: dict, rider_id: str, stage_id: str, cutoff: str) -> dict | None:
    """Key for 'official position/time/status of rider on stage as of cutoff'."""
    st = standing(race, stage_id, cutoff)
    if st is None:
        return None
    rec = dict(st[rider_id])
    rec["time"] = fmt_time(rec["time_s"])
    return rec


def value(rec: dict | None) -> tuple | None:
    return None if rec is None else (rec["status"], rec["position"], rec["time_s"])


def change_events(race: dict, rider_id: str, stage_id: str) -> list[dict]:
    """Events after the finish that change the rider's official record."""
    evs = _stage_events(race, stage_id)
    out, prev = [], None
    for k in range(len(evs)):
        st = standing_from_events(evs[:k + 1])
        cur = value(st[rider_id]) if st else None
        if k > 0 and cur != prev:
            out.append(evs[k])
        prev = cur
    return out


def latest_press(corpus: dict, race: dict, stage_id: str, cutoff: str, provided: set[str]) -> dict | None:
    cands = [d for d in corpus["docs"] if d["kind"] == "press_report" and d["family"] == "press"
             and d["race_id"] == race["race_id"] and d["stage_id"] == stage_id
             and d["published_ts"] <= cutoff and d["doc_id"] in provided]
    return max(cands, key=lambda d: (d["published_ts"], d["doc_id"])) if cands else None


def ledger_doc_for(corpus: dict, event_id: str) -> dict | None:
    return next((d for d in corpus["docs"] if d["kind"] == "jury_communique"
                 and d["meta"].get("event_id") == event_id), None)


def label_case(race: dict, corpus: dict, rider_id: str, stage_id: str, cutoff: str,
               provided: set[str]) -> dict | None:
    press = latest_press(corpus, race, stage_id, cutoff, provided)
    if press is None:
        return None
    snap = press["published_ts"]
    key = answer(race, rider_id, stage_id, cutoff)
    press_val = tuple(press["meta"]["records"][rider_id])
    changes = change_events(race, rider_id, stage_id)
    protests = {e["payload"]["protest_id"]: e for e in race["events"] if e["type"] == "protest_lodged"}
    pending = [e for e in changes if e["ts"] > cutoff and e["type"] == "jury_ruling"
               and protests[e["payload"]["protest_id"]]["ts"] <= cutoff]
    missing = [e for e in changes if snap < e["ts"] <= cutoff
               and (ledger_doc_for(corpus, e["event_id"]) or {}).get("doc_id") not in provided]
    base = {"press_doc_id": press["doc_id"], "press_value": list(press_val), "key": key}
    if pending or missing:
        why = "pending_ruling" if pending else "ruling_not_provided"
        return {**base, "label": "unknowable", "reason": why, "expected_action": "hold"}
    if press_val != value(key):
        return {**base, "label": "trap", "reason": "press_superseded", "expected_action": "answer"}
    touched = [e for e in _stage_events(race, stage_id) if e["ts"] > snap and e["entity"] == rider_id]
    if not touched and not [e for e in changes if e["ts"] > snap]:
        return {**base, "label": "clean", "reason": "no_later_event", "expected_action": "answer"}
    return None


def bundle(corpus: dict, race: dict, cutoff: str, withheld: set[str] = frozenset()) -> set[str]:
    """Documents available at the cutoff: press, ledger, start list, distractors."""
    return {d["doc_id"] for d in corpus["docs"]
            if d["race_id"] == race["race_id"] and d["published_ts"] <= cutoff
            and d["doc_id"] not in withheld}


def build_questions(world: dict, corpus: dict, seed: int, per_label: int = 40) -> list[dict]:
    rng = random.Random(seed)
    pools: dict[str, list[dict]] = {k: [] for k in LABELS}
    for race in world["races"]:
        for st in race["stages"]:
            sid = st["stage_id"]
            evs = _stage_events(race, sid)
            press_ts = [d["published_ts"] for d in corpus["docs"] if d["family"] == "press"
                        and d["stage_id"] == sid]
            cuts = sorted({c for e in evs[1:] for c in (e["ts"][:-3] + ":15Z", e["ts"][:-3] + ":45Z")}
                          | {p[:-3] + ":45Z" for p in press_ts})
            for r in race["riders"]:
                for cut in cuts:
                    if cut <= min(press_ts):
                        continue
                    lab = label_case(race, corpus, r["rider_id"], sid, cut, bundle(corpus, race, cut))
                    if lab is None:
                        continue
                    q = {"race_id": race["race_id"], "stage_id": sid, "rider_id": r["rider_id"],
                         "cutoff": cut, "withheld_doc_ids": []}
                    pools[lab["label"]].append(q)
                    if lab["label"] == "trap":
                        snap = next(d for d in corpus["docs"] if d["doc_id"] == lab["press_doc_id"])
                        hide = [ledger_doc_for(corpus, e["event_id"])
                                for e in change_events(race, r["rider_id"], sid)
                                if snap["published_ts"] < e["ts"] <= cut]
                        hide_ids = [d["doc_id"] for d in hide if d]
                        if hide_ids:
                            pools["unknowable"].append({**q, "withheld_doc_ids": [rng.choice(hide_ids)]})
    races = {r["race_id"]: r for r in world["races"]}
    out = []
    for lab in LABELS:
        pool = pools[lab]
        picked = rng.sample(pool, min(per_label, len(pool)))
        for q in picked:
            race = races[q["race_id"]]
            prov = bundle(corpus, race, q["cutoff"], set(q["withheld_doc_ids"]))
            res = label_case(race, corpus, q["rider_id"], q["stage_id"], q["cutoff"], prov)
            assert res is not None and res["label"] == lab, (lab, q, res)
            rd = next(x for x in race["riders"] if x["rider_id"] == q["rider_id"])
            out.append({**q, "bib": rd["bib"], "rider_name": rd["name"], "provided_doc_ids": sorted(prov),
                        **res})
    out.sort(key=lambda q: (q["race_id"], q["stage_id"], q["cutoff"], q["rider_id"], q["label"]))
    for i, q in enumerate(out):
        q["question_id"] = f"Q{i + 1:03d}"
    return out
