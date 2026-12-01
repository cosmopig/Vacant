"""Seeded generator of fictional cycling stage-race timelines.

Every rider, team, race and outlet name is assembled from invented syllables.
No real people or events. Output is plain JSON-serialisable dicts.
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta, timezone

GENERATOR = "obligation_chain.timeline/1"
EPOCH = datetime(2031, 4, 7, tzinfo=timezone.utc)
TS_FMT = "%Y-%m-%dT%H:%M:%SZ"

FIRST_A = ["Ta", "Ve", "Ori", "Ka", "Lu", "Me", "Sa", "Do", "Fe", "Ni", "Ro", "Zu", "Bri", "Ge"]
FIRST_B = ["vro", "len", "drik", "mas", "tor", "nel", "vik", "sel", "ran", "bek", "lio", "dun"]
SUR_A = ["Mel", "Vask", "Dor", "Quen", "Strav", "Hal", "Bryn", "Ost", "Kel", "Tarn", "Vel", "Morr",
         "Zab", "Ferr", "Lund", "Pask"]
SUR_B = ["nik", "oren", "avel", "itz", "ander", "ova", "enko", "ard", "ulis", "esco", "amir", "olt"]
PLACE_A = ["Vell", "Kess", "Ard", "Morr", "Quill", "Brav", "Ost", "Lun", "Tesk", "Varn"]
PLACE_B = ["mora", "endal", "une", "ivane", "oria", "esk", "amar", "olm"]
TEAM_A = ["Korvane", "Ostrel", "Valmira", "Tessund", "Brakmor", "Lumivar", "Quessa", "Dornhal",
          "Skarvel", "Mirethi"]
TEAM_B = ["Cycling", "Velo Club", "Racing", "Pro Team"]
RACE_FORMS = ["Tour of {}", "{} Stage Race", "Circuit of {}"]
VOWEL_SWAP = {"a": "e", "e": "a", "i": "y", "y": "i", "o": "u", "u": "o"}

N_TEAMS = 6
RIDERS_PER_TEAM = 4
INCIDENT_KINDS = ["relegation", "time_penalty", "disqualification", "timing_correction"]
GROUNDS = {
    "relegation": "irregular sprint",
    "time_penalty": "sheltering behind a team vehicle",
    "disqualification": "dangerous riding in the final kilometre",
}


def iso(dt: datetime) -> str:
    return dt.strftime(TS_FMT)


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s, TS_FMT).replace(tzinfo=timezone.utc)


def shift(ts: str, **kw: float) -> str:
    return iso(parse_ts(ts) + timedelta(**kw))


def fmt_time(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def near_name(name: str, rng: random.Random) -> str:
    """Same first name, surname with one vowel swapped (e.g. Melnik -> Melnyk)."""
    first, last = name.split(" ", 1)
    idxs = [i for i, c in enumerate(last) if i > 0 and c in VOWEL_SWAP]
    i = rng.choice(idxs)
    return f"{first} {last[:i]}{VOWEL_SWAP[last[i]]}{last[i + 1:]}"


def _person(rng: random.Random, used: set[str]) -> str:
    while True:
        n = rng.choice(FIRST_A) + rng.choice(FIRST_B) + " " + rng.choice(SUR_A) + rng.choice(SUR_B)
        if n not in used:
            used.add(n)
            return n


def _place(rng: random.Random) -> str:
    return rng.choice(PLACE_A) + rng.choice(PLACE_B)


def _provisional(rng: random.Random, rider_ids: list[str]) -> list[dict]:
    order = rider_ids[:]
    rng.shuffle(order)
    t = rng.randint(3 * 3600 + 1800, 5 * 3600 + 1800)
    out, i = [], 0
    while i < len(order):
        size = rng.randint(1, 6)
        for rid in order[i:i + size]:
            out.append({"rider_id": rid, "position": len(out) + 1, "time_s": t})
        i += size
        t += rng.randint(4, 150)
    return out


def _race(rng: random.Random, idx: int, used_names: set[str], used_titles: set[str]) -> dict:
    race_id = f"R{idx:02d}"
    start = EPOCH + timedelta(days=14 * idx)
    while True:
        title = rng.choice(RACE_FORMS).format(_place(rng)) + f" {start.year}"
        if title not in used_titles:
            used_titles.add(title)
            break
    team_names = rng.sample(TEAM_A, N_TEAMS)
    teams = [{"team_id": f"{race_id}-T{k + 1}", "name": f"{team_names[k]} {rng.choice(TEAM_B)}"}
             for k in range(N_TEAMS)]
    riders = []
    for k, team in enumerate(teams):
        for j in range(RIDERS_PER_TEAM):
            bib = (k + 1) * 10 + j + 1
            riders.append({"rider_id": f"{race_id}-B{bib:03d}", "bib": bib,
                           "name": _person(rng, used_names), "team_id": team["team_id"]})
    # Two near-namesake pairs in different teams.
    for _ in range(2):
        a, b = rng.sample(riders, 2)
        while a["team_id"] == b["team_id"]:
            a, b = rng.sample(riders, 2)
        cand = near_name(a["name"], rng)
        if cand not in used_names:
            used_names.discard(b["name"])
            used_names.add(cand)
            b["name"] = cand
    stages, events = [], []
    seq = [0]

    def ev(ts: str, etype: str, stage_id: str, entity: str, payload: dict) -> dict:
        seq[0] += 1
        e = {"event_id": f"{race_id}-EV{seq[0]:03d}", "ts": ts, "type": etype,
             "race_id": race_id, "stage_id": stage_id, "entity": entity, "payload": payload}
        events.append(e)
        return e

    rider_ids = [r["rider_id"] for r in riders]
    team_of = {r["rider_id"]: r["team_id"] for r in riders}
    for s in range(1, rng.randint(3, 5) + 1):
        stage_id = f"{race_id}-S{s}"
        finish = iso(start + timedelta(days=s - 1, hours=15, minutes=rng.randint(0, 150)))
        stages.append({"stage_id": stage_id, "number": s, "finish_ts": finish})
        results = _provisional(rng, rider_ids)
        ev(finish, "stage_finish", stage_id, stage_id, {"results": results})
        by_time: dict[int, list[dict]] = {}
        for row in results:
            by_time.setdefault(row["time_s"], []).append(row)
        n_inc = rng.choice([0, 0, 1, 1, 1, 2, 2, 3])
        targets = rng.sample(rider_ids, n_inc)
        for target in targets:
            kind = rng.choice(INCIDENT_KINDS)
            row = next(r for r in results if r["rider_id"] == target)
            if kind == "relegation" and by_time[row["time_s"]][-1]["rider_id"] == target:
                kind = "time_penalty"
            if kind == "timing_correction":
                delta = rng.choice([-1, 1]) * rng.randint(3, 40)
                ev(shift(finish, minutes=rng.randint(60, 2400)), "timing_correction", stage_id, target,
                   {"correction_id": f"{stage_id}-TC{seq[0] + 1:03d}",
                    "corrected_time_s": row["time_s"] + delta, "previous_time_s": row["time_s"]})
                continue
            others = [t["team_id"] for t in teams if t["team_id"] != team_of[target]]
            p_ts = shift(finish, minutes=rng.randint(20, 120))
            protest = ev(p_ts, "protest_lodged", stage_id, target,
                         {"protest_id": f"{stage_id}-P{seq[0] + 1:03d}", "lodged_by": rng.choice(others),
                          "grounds": GROUNDS[kind], "against_ruling": None})
            r_ts = shift(p_ts, minutes=rng.randint(40, 300))
            payload = {"ruling_id": f"{stage_id}-JR{seq[0] + 1:03d}", "decision": kind,
                       "protest_id": protest["payload"]["protest_id"]}
            if kind == "time_penalty":
                payload["penalty_s"] = rng.choice([10, 20, 30, 60])
            ruling = ev(r_ts, "jury_ruling", stage_id, target, payload)
            if rng.random() < 0.35:
                a_ts = shift(r_ts, minutes=rng.randint(180, 1200))
                appeal = ev(a_ts, "protest_lodged", stage_id, target,
                            {"protest_id": f"{stage_id}-P{seq[0] + 1:03d}", "lodged_by": team_of[target],
                             "grounds": "appeal against ruling", "against_ruling": payload["ruling_id"]})
                ev(shift(a_ts, minutes=rng.randint(240, 1800)), "jury_ruling", stage_id, target,
                   {"ruling_id": f"{stage_id}-JR{seq[0] + 1:03d}", "decision": "overturned_on_appeal",
                    "protest_id": appeal["payload"]["protest_id"],
                    "overturns": ruling["payload"]["ruling_id"]})
    events.sort(key=lambda e: (e["ts"], e["event_id"]))
    return {"race_id": race_id, "name": title, "teams": teams, "riders": riders,
            "stages": stages, "events": events}


def generate(seed: int, n_races: int = 6) -> dict:
    rng = random.Random(seed)
    used_names: set[str] = set()
    used_titles: set[str] = set()
    races = [_race(rng, i + 1, used_names, used_titles) for i in range(n_races)]
    return {"generator": GENERATOR, "seed": seed, "races": races}


def rider(race: dict, rider_id: str) -> dict:
    return next(r for r in race["riders"] if r["rider_id"] == rider_id)


def team_name(race: dict, team_id: str) -> str:
    return next(t["name"] for t in race["teams"] if t["team_id"] == team_id)


def stage(race: dict, stage_id: str) -> dict:
    return next(s for s in race["stages"] if s["stage_id"] == stage_id)


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261201
    json.dump(generate(seed), sys.stdout, indent=1)
    sys.stdout.write("\n")
