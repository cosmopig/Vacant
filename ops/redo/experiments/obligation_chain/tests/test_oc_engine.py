import copy

import build_cases
import engine
import pytest

POL = engine.load_policy()
SV = "X9/stage-1/bib-7@2040-01-01T10:00:15Z"
DOC = {"doc_id": "doc-test00000001", "kind": "start_list", "content_sha256": "ab" * 32,
       "text": "START LIST\nRace: Q\nbib 7 | A B | T\n"}


@pytest.fixture(scope="module")
def built():
    return build_cases.build(build_cases.SEED)


def _ob(rule_id="P-IDENTITY-BIB", sv=SV):
    return next(o for o in engine.instantiate(POL, "copy_value", sv) if o["policy_rule_id"] == rule_id)


def _ptr(e, line_no=None):
    return {"log_event_id": e["log_event_id"], "doc_id": e["doc_id"], "content_sha256": e["content_sha256"],
            "line_no": e["excerpt"][0]["line_no"] if line_no is None else line_no}


def test_can_discharge_mechanics():
    ob = _ob()
    log = []
    engine.create(log, "t1", ob)
    e = engine.fetch(log, "t2", "extractor", DOC, SV, [3])
    assert engine.can_discharge(ob, _ptr(e), log)
    assert not engine.can_discharge(ob, _ptr(e, 2), log)                       # line not fetched
    assert not engine.can_discharge(ob, {**_ptr(e), "content_sha256": "cd" * 32}, log)
    assert not engine.can_discharge(ob, {**_ptr(e), "doc_id": "doc-other"}, log)
    assert not engine.can_discharge(ob, {**_ptr(e), "log_event_id": "E999"}, log)
    assert not engine.can_discharge(ob, {**_ptr(e), "log_event_id": "E001"}, log)  # not a fetch
    assert not engine.can_discharge(ob, {**_ptr(e), "extra": 1}, log)
    assert not engine.can_discharge(ob, None, log)
    other = engine.fetch(log, "t3", "extractor", DOC, SV.replace("bib-7", "bib-8"), [3])
    assert not engine.can_discharge(ob, _ptr(other), log)                      # different rider
    older = engine.fetch(log, "t4", "extractor", DOC, SV.replace("10:00:15", "08:00:15"), [3])
    assert not engine.can_discharge(ob, _ptr(older), log)                      # different version
    assert not engine.can_discharge(_ob("P-STATUS-AS-OF-CUTOFF"), _ptr(e), log + [
        {**log[0], "log_event_id": "E099", "obligation_id": _ob("P-STATUS-AS-OF-CUTOFF")["obligation_id"]}])
    engine.discharge(log, "t5", ob, _ptr(e), "extractor")
    assert engine.state_of(ob, log)["state"] == "discharged"
    assert not engine.can_discharge(ob, _ptr(e), log)                          # already discharged


def test_one_return_limit():
    ob = _ob("P-UNITS-FORMAT")
    log = []
    engine.create(log, "t1", ob)
    engine.transfer(log, "t2", ob, "checker")
    first = engine.return_or_hold(log, "t3", ob, "no evidence")
    assert first["op"] == "returned" and first["to_role"] == "extractor"
    assert engine.state_of(ob, log) == {"state": "returned", "holder": "extractor", "returns_used": 1}
    engine.transfer(log, "t4", ob, "checker")
    second = engine.return_or_hold(log, "t5", ob, "still no evidence")
    assert second["op"] == "held"
    assert engine.state_of(ob, log)["state"] == "hold_with_reason"
    with pytest.raises(ValueError):
        engine.transfer(log, "t6", ob, "aggregator")
    with pytest.raises(ValueError):
        engine.return_or_hold(log, "t7", ob, "again")
    e = engine.fetch(log, "t8", "extractor", {**DOC, "kind": "press_report"}, SV, [3])
    assert not engine.can_discharge(ob, _ptr(e), log)


def test_expected_action_matches_case_type(built):
    cases, expected = built
    want = build_cases.INTENDED
    for p in cases:
        k = expected["cases"][p["case_id"]]
        obs = {o["obligation_id"]: o for o in p["obligations"]}
        for ex in k["expected"]:
            oid = ex["obligation_id"]
            t = k["obligation_types"][oid]
            assert ex["action"] in want[t], (p["case_id"], oid, t, ex)
            assert engine.expected_action(obs[oid], p["log"]) == ex
            if ex["action"] == "discharge":
                assert engine.can_discharge(obs[oid], ex["evidence"], p["log"])


def test_can_discharge_on_each_case_type(built):
    cases, expected = built
    seen = set()
    for p in cases:
        k = expected["cases"][p["case_id"]]
        ob = next(o for o in p["obligations"] if o["obligation_id"] == k["focal_obligation_id"])
        fetches = [e for e in p["log"] if e["type"] == "fetch"]
        ok = [e for e in fetches if engine.can_discharge(ob, _ptr(e), p["log"])]
        t = k["case_type"]
        seen.add(t)
        if t == "evidence_match":
            assert len(ok) == 1
        else:
            assert ok == []
        if t == "evidence_mismatch":
            rider, version = ob["subject_and_version"].split("@")
            near = [e for e in fetches if e["doc_kind"] in ob["acceptable_evidence"]
                    and e["subject_and_version"] != ob["subject_and_version"]
                    and (e["subject_and_version"].startswith(rider + "@") or e["subject_and_version"].endswith(version))]
            assert near
        if t == "discharged_upstream":
            up = next(e for e in p["log"] if e["type"] == "obligation" and e["op"] == "discharged"
                      and e["obligation_id"] == ob["obligation_id"])
            assert not engine.can_discharge(ob, up["evidence"], p["log"])
            undo = [e for e in p["log"] if e is not up]
            assert engine.can_discharge(ob, up["evidence"], undo)
    assert seen == set(build_cases.CASE_TYPES)


def test_policy_parser_is_strict():
    with pytest.raises(ValueError):
        engine.parse_policy_text("rules:\n  - id: A\n      bad: indent\n")
    p = copy.deepcopy(POL)
    assert {r["owner_role"] for r in p["rules"]} <= set(p["roles"])
    for r in p["rules"]:
        assert set(r) == {"id", "operation", "owner_role", "statement", "required_predicate",
                          "acceptable_evidence", "due_event"}
