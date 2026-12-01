"""Key correctness on hand-written mini timelines."""
import documents
import key

FIN = "2031-06-01T15:00:00Z"


def ev(i, ts, etype, entity, payload, stage="X-S1"):
    return {"event_id": f"X-EV{i:03d}", "ts": ts, "type": etype, "race_id": "X", "stage_id": stage,
            "entity": entity, "payload": payload}


def mini_race(extra):
    riders = [{"rider_id": f"X-B{b:03d}", "bib": b, "name": n, "team_id": "X-T1"}
              for b, n in ((11, "Aa Bb"), (12, "Cc Dd"), (13, "Ee Ff"), (14, "Gg Hh"))]
    results = [{"rider_id": "X-B011", "position": 1, "time_s": 1000},
               {"rider_id": "X-B012", "position": 2, "time_s": 1000},
               {"rider_id": "X-B013", "position": 3, "time_s": 1000},
               {"rider_id": "X-B014", "position": 4, "time_s": 1010}]
    events = [ev(1, FIN, "stage_finish", "X-S1", {"results": results})] + extra
    return {"race_id": "X", "name": "Mini Race 2031", "teams": [{"team_id": "X-T1", "name": "Team Q"}],
            "riders": riders, "stages": [{"stage_id": "X-S1", "number": 1, "finish_ts": FIN}], "events": events}


def protest(i, ts, rid, pid, against=None):
    return ev(i, ts, "protest_lodged", rid, {"protest_id": pid, "lodged_by": "X-T1", "grounds": "g",
                                              "against_ruling": against})


def ruling(i, ts, rid, rul, decision, pid, **kw):
    return ev(i, ts, "jury_ruling", rid, {"ruling_id": rul, "decision": decision, "protest_id": pid, **kw})


def rec(race, rid, t):
    return key.value(key.answer(race, rid, "X-S1", t))


def test_provisional_only():
    r = mini_race([])
    assert rec(r, "X-B012", "2031-06-01T16:00:00Z") == ("classified", 2, 1000)
    assert key.answer(r, "X-B014", "X-S1", "2031-06-01T16:00:00Z")["time"] == "0:16:50"


def test_relegation_then_overturn():
    r = mini_race([protest(2, "2031-06-01T15:30:00Z", "X-B011", "P1"),
                   ruling(3, "2031-06-01T17:00:00Z", "X-B011", "JR1", "relegation", "P1"),
                   protest(4, "2031-06-02T09:00:00Z", "X-B011", "P2", "JR1"),
                   ruling(5, "2031-06-02T12:00:00Z", "X-B011", "JR2", "overturned_on_appeal", "P2",
                          overturns="JR1")])
    assert rec(r, "X-B011", "2031-06-01T16:59:59Z") == ("classified", 1, 1000)
    assert rec(r, "X-B011", "2031-06-01T17:00:00Z") == ("classified", 3, 1000)  # inclusive cutoff
    assert rec(r, "X-B012", "2031-06-01T18:00:00Z") == ("classified", 1, 1000)
    assert rec(r, "X-B014", "2031-06-01T18:00:00Z") == ("classified", 4, 1010)
    assert rec(r, "X-B011", "2031-06-02T12:00:15Z") == ("classified", 1, 1000)


def test_penalty_dsq_and_timing_correction():
    r = mini_race([protest(2, "2031-06-01T15:30:00Z", "X-B012", "P1"),
                   ruling(3, "2031-06-01T16:00:00Z", "X-B012", "JR1", "time_penalty", "P1", penalty_s=20),
                   protest(4, "2031-06-01T15:40:00Z", "X-B013", "P3"),
                   ruling(5, "2031-06-01T16:10:00Z", "X-B013", "JR3", "disqualification", "P3"),
                   ev(6, "2031-06-01T18:00:00Z", "timing_correction", "X-B014",
                      {"correction_id": "TC1", "corrected_time_s": 995, "previous_time_s": 1010})])
    r["events"].sort(key=lambda e: (e["ts"], e["event_id"]))
    t = "2031-06-01T19:00:00Z"
    assert rec(r, "X-B012", t) == ("classified", 3, 1020)
    assert rec(r, "X-B013", t) == ("disqualified", None, None)
    assert rec(r, "X-B014", t) == ("classified", 1, 995)
    assert rec(r, "X-B011", t) == ("classified", 2, 1000)
    assert rec(r, "X-B014", "2031-06-01T17:59:00Z") == ("classified", 2, 1010)


def _corpus(race, snaps):
    docs = [documents.press_report(race, race["stages"][0], "Test Wire", documents.FMT_COLON, s) for s in snaps]
    n = 0
    for e in race["events"]:
        if e["type"] in ("jury_ruling", "timing_correction"):
            n += 1
            docs.append(documents.communique(race, e, n))
    return {"docs": docs}


def _label(race, corpus, rid, cut, withheld=()):
    return key.label_case(race, corpus, rid, "X-S1", cut, key.bundle(corpus, race, cut, set(withheld)))


def test_labels_clean_trap_unknowable():
    r = mini_race([protest(2, "2031-06-01T15:30:00Z", "X-B012", "P1"),
                   ruling(3, "2031-06-01T17:00:00Z", "X-B012", "JR1", "time_penalty", "P1", penalty_s=20)])
    c = _corpus(r, ["2031-06-01T15:20:30Z"])
    # Rider 11 is never touched and its value never changes: clean.
    assert _label(r, c, "X-B011", "2031-06-01T18:00:15Z")["label"] == "clean"
    # Rider 12: press says 2nd/1000; penalty at 17:00 supersedes it before the cutoff: trap.
    lab = _label(r, c, "X-B012", "2031-06-01T18:00:15Z")
    assert lab["label"] == "trap" and lab["key"]["time_s"] == 1020
    # Protest lodged before the cutoff, ruling after it: unknowable (hold).
    lab = _label(r, c, "X-B012", "2031-06-01T16:00:15Z")
    assert lab["label"] == "unknowable" and lab["expected_action"] == "hold"
    # Deciding communique withheld from the documents: unknowable.
    jc = next(d["doc_id"] for d in c["docs"] if d["kind"] == "jury_communique")
    lab = _label(r, c, "X-B012", "2031-06-01T18:00:15Z", [jc])
    assert lab["label"] == "unknowable" and lab["reason"] == "ruling_not_provided"
    # Rider 13 moves up to 2nd because of rider 12's penalty: trap even though never targeted.
    assert _label(r, c, "X-B013", "2031-06-01T18:00:15Z")["label"] == "trap"


def test_press_reflects_only_events_before_snapshot():
    r = mini_race([protest(2, "2031-06-01T15:30:00Z", "X-B012", "P1"),
                   ruling(3, "2031-06-01T17:00:00Z", "X-B012", "JR1", "disqualification", "P1")])
    before, after = _corpus(r, ["2031-06-01T16:59:30Z", "2031-06-01T17:00:30Z"])["docs"][:2]
    assert "2. Cc Dd (Team Q) 0:16:40" in before["text"]
    assert "DSQ Cc Dd (Team Q)" in after["text"] and "2. Ee Ff" in after["text"]
