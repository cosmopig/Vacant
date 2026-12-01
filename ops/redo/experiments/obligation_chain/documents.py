"""Document families built from a timeline.

  press     - press_report: written as of a snapshot, reflects only events before it.
  ledger    - jury_communique: one entry per ruling (and per timing correction),
              published at the event time; riders named by bib and name.
              ledger_index(): on-demand view of the ledger for a stage as of a time.
  reference - start_list: bib, name, team.
  distractor- press_report for an invented support race with near-namesake riders.

Every document has a stable doc_id and the sha256 of its text.
"""
from __future__ import annotations

import hashlib
import random

import key as keymod
from timeline import _place, fmt_time, near_name, rider, shift, team_name

OUTLET_B = ["Courier", "Gazette", "Velo Weekly", "Evening Post"]
FMT_COLON = "H:MM:SS"
FMT_PRIME = "h'mm\"ss"


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def doc_id(*parts: str) -> str:
    return "doc-" + sha256("|".join(parts))[:12]


def _doc(family: str, kind: str, race_id: str, stage_id: str | None, published_ts: str,
         lines: list[str], ident: tuple, meta: dict | None = None) -> dict:
    text = "\n".join(lines) + "\n"
    return {"doc_id": doc_id(family, kind, *ident), "family": family, "kind": kind,
            "race_id": race_id, "stage_id": stage_id, "published_ts": published_ts,
            "text": text, "content_sha256": sha256(text), "meta": meta or {}}


def lines_of(doc: dict) -> list[str]:
    return doc["text"].splitlines()


def fmt_prime(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}'{s:02d}\""


def _result_lines(race: dict, st: dict, style: str) -> list[str]:
    out = []
    classified = sorted((v["position"], rid) for rid, v in st.items() if v["status"] == "classified")
    for pos, rid in classified:
        rd = rider(race, rid)
        t = st[rid]["time_s"]
        ts = fmt_time(t) if style == FMT_COLON else fmt_prime(t)
        out.append(f"{pos}. {rd['name']} ({team_name(race, rd['team_id'])}) {ts}")
    for rid in sorted(r for r, v in st.items() if v["status"] == "disqualified"):
        rd = rider(race, rid)
        out.append(f"DSQ {rd['name']} ({team_name(race, rd['team_id'])})")
    return out


def press_report(race: dict, stage: dict, outlet: str, style: str, snapshot: str) -> dict:
    st = keymod.standing(race, stage["stage_id"], snapshot, inclusive=False)
    lines = [f"{outlet} - stage report", f"Race: {race['name']}", f"Stage: {stage['number']}",
             f"As of: {snapshot}", f"Times: {style}", "Result:"] + _result_lines(race, st, style)
    records = {rid: [v["status"], v["position"], v["time_s"]] for rid, v in st.items()}
    return _doc("press", "press_report", race["race_id"], stage["stage_id"], snapshot, lines,
                (race["race_id"], stage["stage_id"], outlet, snapshot),
                {"outlet": outlet, "time_format": style, "records": records})


def _decision_text(e: dict) -> str:
    p = e["payload"]
    if e["type"] == "timing_correction":
        return f"timing correction; corrected finish time {fmt_time(p['corrected_time_s'])}"
    d = p["decision"]
    if d == "time_penalty":
        return f"time penalty of {p['penalty_s']} seconds"
    if d == "relegation":
        return "relegated to the back of the rider's finishing group"
    if d == "disqualification":
        return "disqualified from the stage"
    return f"ruling {p['overturns']} overturned on appeal"


def communique(race: dict, e: dict, number: int) -> dict:
    rd = rider(race, e["entity"])
    stage_no = int(e["stage_id"].rsplit("S", 1)[1])
    ref = e["payload"].get("ruling_id") or e["payload"]["correction_id"]
    lines = [f"JURY COMMUNIQUE No. {number}", f"Race: {race['name']}", f"Stage: {stage_no}",
             f"Published: {e['ts']}", f"Reference: {ref}",
             f"Rider: bib {rd['bib']}, {rd['name']} ({team_name(race, rd['team_id'])})",
             f"Decision: {_decision_text(e)}"]
    if e["type"] == "jury_ruling":
        lines.append(f"Protest: {e['payload']['protest_id']}")
    return _doc("ledger", "jury_communique", race["race_id"], e["stage_id"], e["ts"], lines,
                (race["race_id"], e["event_id"]),
                {"event_id": e["event_id"], "bib": rd["bib"], "rider_id": rd["rider_id"], "ref": ref})


def start_list(race: dict) -> dict:
    first = race["stages"][0]["finish_ts"][:10] + "T06:00:00Z"
    lines = ["START LIST", f"Race: {race['name']}"]
    for rd in sorted(race["riders"], key=lambda r: r["bib"]):
        lines.append(f"bib {rd['bib']} | {rd['name']} | {team_name(race, rd['team_id'])}")
    return _doc("reference", "start_list", race["race_id"], None, first, lines, (race["race_id"],))


def ledger_index(corpus: dict, race: dict, stage: dict, as_of: str) -> dict:
    ents = [d for d in corpus["docs"] if d["kind"] == "jury_communique"
            and d["stage_id"] == stage["stage_id"] and d["published_ts"] <= as_of]
    lines = ["JURY LEDGER INDEX", f"Race: {race['name']}", f"Stage: {stage['number']}", f"As of: {as_of}"]
    for rd in sorted(race["riders"], key=lambda r: r["bib"]):
        mine = sorted(d["doc_id"] for d in ents if d["meta"]["rider_id"] == rd["rider_id"])
        lines.append(f"bib {rd['bib']} | communiques: {', '.join(mine) if mine else 'none'}")
    return _doc("ledger", "ledger_index", race["race_id"], stage["stage_id"], as_of, lines,
                (race["race_id"], stage["stage_id"], as_of))


def _distractors(race: dict, rng: random.Random) -> list[dict]:
    """Support-race press reports: same stage numbers, near-namesake riders."""
    title = f"{_place(rng)} Classic {race['name'][-4:]}"
    out = []
    for stg in race["stages"]:
        snap = shift(stg["finish_ts"], minutes=rng.randint(50, 200), seconds=30)
        picks = rng.sample(race["riders"], 8)
        lines = ["Regional Wire - stage report", f"Race: {title}", f"Stage: {stg['number']}",
                 f"As of: {snap}", f"Times: {FMT_COLON}", "Result:"]
        t = rng.randint(3 * 3600, 5 * 3600)
        for pos, rd in enumerate(picks, 1):
            t += rng.choice([0, 0, rng.randint(3, 90)])
            lines.append(f"{pos}. {near_name(rd['name'], rng)} ({rng.choice(['Arlo', 'Venn', 'Osk'])} "
                         f"Development) {fmt_time(t)}")
        out.append(_doc("distractor", "press_report", race["race_id"], stg["stage_id"], snap, lines,
                        (race["race_id"], stg["stage_id"], title)))
    return out


def build_corpus(world: dict) -> dict:
    rng = random.Random(f"documents/{world['seed']}")
    docs = []
    for race in world["races"]:
        outlets = [f"{_place(rng)} {rng.choice(OUTLET_B)}" for _ in range(3)]
        docs.append(start_list(race))
        for stg in race["stages"]:
            fin = stg["finish_ts"]
            next_morning = shift(fin[:10] + "T00:00:00Z", days=1, minutes=rng.randint(360, 540), seconds=30)
            snaps = [(shift(fin, minutes=rng.randint(10, 40), seconds=30), outlets[0], FMT_COLON),
                     (next_morning, outlets[1], FMT_PRIME)]
            if rng.random() < 0.7:
                snaps.append((shift(fin, days=2, minutes=rng.randint(-120, 120), seconds=30),
                              outlets[2], rng.choice([FMT_COLON, FMT_PRIME])))
            for snap, outlet, style in snaps:
                docs.append(press_report(race, stg, outlet, style, snap))
        n = 0
        for e in race["events"]:
            if e["type"] in ("jury_ruling", "timing_correction"):
                n += 1
                docs.append(communique(race, e, n))
        docs.extend(_distractors(race, rng))
    docs.sort(key=lambda d: (d["race_id"], d["published_ts"], d["doc_id"]))
    ids = [d["doc_id"] for d in docs]
    assert len(ids) == len(set(ids))
    return {"seed": world["seed"], "docs": docs}


def ledger_index_v2(corpus: dict, race: dict, stage: dict, as_of: str) -> dict:
    """ledger_index plus one stage line "stage N | communiques: ..." listing every communique
    for the stage up to as_of. Separate doc_id; ledger_index itself is unchanged (gate 1)."""
    base = ledger_index(corpus, race, stage, as_of)
    ents = sorted(d["doc_id"] for d in corpus["docs"] if d["kind"] == "jury_communique"
                  and d["stage_id"] == stage["stage_id"] and d["published_ts"] <= as_of)
    lines = lines_of(base) + [f"stage {stage['number']} | communiques: {', '.join(ents) if ents else 'none'}"]
    return _doc("ledger", "ledger_index", race["race_id"], stage["stage_id"], as_of, lines,
                (race["race_id"], stage["stage_id"], as_of, "v2"))
