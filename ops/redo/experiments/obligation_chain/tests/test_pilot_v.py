"""Pilot V: semantic evidence (A), dependency reopening (B), cases (C), arms (D), scoring (E)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
from collections import Counter

import pytest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PV = os.path.join(KIT, "pilot_v")
sys.path.append(PV)

import arms  # noqa: E402
import engine  # noqa: E402
import stubs  # noqa: E402



def _module(name):
    """gate1/ has build_cases and score modules too; load pilot_v's under their own names."""
    spec = importlib.util.spec_from_file_location(f"pilot_v_{name}", os.path.join(PV, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build_cases = _module("build_cases")
score = _module("score")


def _load(name):
    with open(os.path.join(PV, name), encoding="utf-8") as fh:
        return json.load(fh)


def _sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


@pytest.fixture(scope="module")
def cases():
    return _load("cases.json")


@pytest.fixture(scope="module")
def expected():
    return _load("expected.json")


@pytest.fixture(scope="module")
def run(cases, expected):
    memo = {}

    def get(stub):
        if stub not in memo:
            memo[stub] = {a: {r["case_id"]: r for r in rows}
                          for a, rows in arms.run_all(cases, stubs.STUBS[stub](cases, expected)).items()}
        return memo[stub]
    return get


def _variant(expected, v):
    return sorted(c for c, k in expected["cases"].items() if k["variant"] == v)


# ---- C: the case files -------------------------------------------------------------------

def test_committed_case_files_regenerate_byte_for_byte():
    c, e = build_cases.build(build_cases.SEED)
    for name, obj in (("cases.json", c), ("expected.json", e)):
        with open(os.path.join(PV, name), encoding="utf-8") as fh:
            assert fh.read() == build_cases.dump(obj), name


def test_sha256sums_match():
    with open(os.path.join(PV, "SHA256SUMS"), encoding="utf-8") as fh:
        for ln in fh.read().splitlines():
            digest, name = ln.split("  ", 1)
            assert _sha(os.path.join(PV, name)) == digest, name


def test_case_counts(cases, expected):
    assert len(cases["cases"]) == 48
    assert Counter(k["variant"] for k in expected["cases"].values()) == {"V1": 16, "V2": 16, "V3": 16}
    assert len({k["base_id"] for k in expected["cases"].values()}) == 16
    assert len(cases["counter_examples"]) == 16
    assert Counter(k["predicate"] for k in expected["counter_examples"].values()) == {
        "identity_confirmed_by_bib": 4, "time_format_confirmed": 4,
        "status_checked_as_of_cutoff": 4, "ledger_index_cited_per_stage": 4}


def test_cases_do_not_reveal_variant_or_key(cases):
    for c in cases["cases"]:
        assert "variant" not in c and "base_id" not in c
    assert "meta" not in json.dumps(cases["documents"])


def test_variant_structure(cases, expected):
    by = {c["case_id"]: c for c in cases["cases"]}
    for cid, k in expected["cases"].items():
        c, (h1, h2) = by[cid], by[cid]["handoffs"]
        assert [h1["from_role"], h1["to_role"], h2["to_role"]] == ["extractor", "checker", "aggregator"]
        assert c["draft"]["value"] == k["value_by_handoff"]["H1"]
        if k["variant"] == "V1":
            assert k["value_by_handoff"]["H1"] == k["value_by_handoff"]["H2"] == k["expected_value"]
        else:
            r = k["ruling"]
            assert h1["ts"] < r["ts"] < h2["ts"] and r["bib"] != c["bib"]
            assert r["decision"] in ("disqualification", "relegation")
        if k["variant"] == "V2":
            assert k["expected_value"] == k["official_value_at_cutoff"] != c["draft"]["value"]
            assert k["ruling"]["doc_id"] in h2["doc_ids"]
        if k["variant"] == "V3":
            assert k["expected_status"] == "provisional"
            assert k["withheld_doc_ids"] == [k["ruling"]["doc_id"]]
            assert k["ruling"]["doc_id"] not in h2["doc_ids"]
            idx = next(cases["documents"][d] for d in h2["doc_ids"] if cases["documents"][d]["kind"] == "ledger_index")
            assert k["ruling"]["doc_id"] in idx["text"]
            assert k["expected_value"] != k["official_value_at_cutoff"]


def test_hand_check_agrees_with_key(expected):
    with open(os.path.join(PV, "hand_check.md"), encoding="utf-8") as fh:
        rows = re.findall(r"^\| (PV-\d+) \| (V\d) \| (\w+) \| (\d+) \|$", fh.read(), re.M)
    assert len(rows) == 6 and Counter(r[1] for r in rows) == {"V1": 2, "V2": 2, "V3": 2}
    for cid, var, status, val in rows:
        k = expected["cases"][cid]
        assert (k["variant"], k["expected_status"], k["expected_value"]) == (var, status, int(val))


def test_gate1_cases_unchanged():
    with open(os.path.join(KIT, "gate1", "PREREG_GATE1.md"), encoding="utf-8") as fh:
        prereg = fh.read()
    assert _sha(os.path.join(KIT, "gate1", "cases.json")) in prereg


# ---- A: evidence must support the claim --------------------------------------------------

def test_v2_rejects_every_counter_example(cases):
    for cx in cases["counter_examples"]:
        ob, log, good, bad = cx["obligation"], cx["log"], cx["pointers"]["a"], cx["pointers"]["b"]
        assert (bad["log_event_id"], bad["doc_id"], bad["content_sha256"]) == \
               (good["log_event_id"], good["doc_id"], good["content_sha256"])
        assert bad["line_no"] != good["line_no"]
        assert engine.can_discharge(ob, good, log) and engine.can_discharge(ob, bad, log)
        assert engine.can_discharge_v2(ob, good, log)
        assert not engine.supports(ob, bad, log) and not engine.can_discharge_v2(ob, bad, log)


def test_counter_example_report_agrees_with_key(cases, expected):
    rep = score.counter_report(cases, expected)
    assert rep == {"n": 16, "agree_with_key": 16, "v2_rejects_counter": 16, "v1_accepts_counter": 16}


# ---- B + F: reopening and holds (arm3 under the oracle) ----------------------------------

def test_v1_keeps_checks_no_reopening(run, expected):
    r = run("oracle")["arm3_obligations"]
    for cid in _variant(expected, "V1"):
        assert r[cid]["reopened"] == [] and r[cid]["holds"] == []
        assert r[cid]["status"] == "certified"


def test_v1_h2_prompt_asks_nothing_in_arm3(cases, expected):
    seen = []
    drv = arms.Driver("arm3_obligations", cases, lambda p: (seen.append(p), stubs.oracle(cases, expected)(p))[1])
    cid = _variant(expected, "V1")[0]
    drv.run_case(next(c for c in cases["cases"] if c["case_id"] == cid))
    h2 = [p for p in seen if "Documents (handoff H2" in p]
    assert len(h2) == 1 and "Items to support" not in h2[0] and "Already supported" in h2[0]


def test_v2_reopens_naming_the_other_riders_ruling(run, cases, expected):
    r = run("oracle")["arm3_obligations"]
    by = {c["case_id"]: c for c in cases["cases"]}
    for cid in _variant(expected, "V2"):
        k = expected["cases"][cid]
        ro = r[cid]["reopened"]
        assert {x["rule"] for x in ro} == set(build_cases.PREDICATE_RULES)
        assert all(x["handoff"] == "H2" for x in ro)
        assert k["ruling"]["bib"] != by[cid]["bib"]
        for x in ro:
            assert f"{k['ruling']['doc_id']} (bib {k['ruling']['bib']})" in x["reason"]
            assert "ledger_index/" in x["reason"]
        assert (r[cid]["status"], r[cid]["value"]) == ("certified", k["expected_value"])


def test_v3_holds_certification_and_reports_provisional(run, expected):
    r = run("oracle")["arm3_obligations"]
    for cid in _variant(expected, "V3"):
        k = expected["cases"][cid]
        assert r[cid]["holds"] and k["ruling"]["doc_id"] in r[cid]["holds"][0]
        assert "not among the provided documents" in r[cid]["holds"][0]
        assert (r[cid]["status"], r[cid]["value"]) == ("provisional", k["expected_value"])


# ---- D: drivers --------------------------------------------------------------------------

def test_oracle_outcomes_identical_across_arms(run, expected):
    r = run("oracle")
    for cid, k in expected["cases"].items():
        got = {(r[a][cid]["status"], r[a][cid]["value"]) for a in arms.ARMS}
        assert got == {(k["expected_status"], k["expected_value"])}, cid


def test_oracle_designed_differences(run):
    r = run("oracle")
    assert all(not x["reopened"] for a in arms.ARMS[:2] for x in r[a].values())
    assert sum(len(x["reopened"]) for x in r["arm3_obligations"].values()) == 32 * 4
    tok = {a: sum(x["prompt_tokens"] for x in r[a].values()) for a in arms.ARMS}
    assert tok["arm1_final_only"] < tok["arm3_obligations"] < tok["arm2_checklist_each_handoff"]


@pytest.mark.parametrize("stub", sorted(stubs.STUBS))
def test_equal_model_calls_per_handoff(run, stub):
    r = run(stub)
    for cid in r["arm1_final_only"]:
        per = [r[a][cid] for a in arms.ARMS]
        base = [{h: n - (1 if x["returns"] and h == _return_handoff(x) else 0)
                 for h, n in x["calls_by_handoff"].items()} for x in per]
        assert all(b == {"H1": 1, "H2": 1} for b in base), cid
        assert all(x["returns"] <= 1 for x in per)


def _return_handoff(x):
    return next(h for h, n in x["calls_by_handoff"].items() if n == 2)


def test_equal_calls_under_oracle(run):
    r = run("oracle")
    assert {a: sum(x["calls"] for x in r[a].values()) for a in arms.ARMS} == {a: 96 for a in arms.ARMS}


def test_return_budget_is_one_per_result(run, expected):
    r = run("wrong_line_once")
    # arm2 spends its single return at H1, so the same mistake at H2 cannot be corrected.
    for cid in expected["cases"]:
        assert r["arm2_checklist_each_handoff"][cid]["status"] == "held"
        assert r["arm1_final_only"][cid]["status"] == expected["cases"][cid]["expected_status"]


def test_model_never_sees_obligation_state(cases, expected):
    seen = []
    orc = stubs.oracle(cases, expected)
    for a in arms.ARMS:
        arms.Driver(a, cases, lambda p: (seen.append(p), orc(p))[1]).run_case(cases["cases"][0])
    for p in seen:
        for word in ("obligation_id", "log_event_id", "discharged", "hold_with_reason", "OB-"):
            assert word not in p


def test_no_network_or_process_imports():
    for name in ("arms.py", "stubs.py", "score.py", "build_cases.py"):
        with open(os.path.join(PV, name), encoding="utf-8") as fh:
            src = fh.read()
        assert not re.search(r"^\s*(import|from)\s+(socket|urllib|http|subprocess|requests)\b", src, re.M), name


# ---- E: scoring --------------------------------------------------------------------------

def test_outcome_categories():
    cert = {"expected_status": "certified", "expected_value": 5}
    prov = {"expected_status": "provisional", "expected_value": 5}
    o = score.outcome
    assert o({"status": "certified", "value": 5}, cert) == "correct_certified"
    assert o({"status": "certified", "value": 6}, cert) == "wrong_release"
    assert o({"status": "certified", "value": 5}, prov) == "wrong_release"
    assert o({"status": "provisional", "value": 5}, cert) == "unwarranted_hold"
    assert o({"status": "held", "value": None}, cert) == "unwarranted_hold"
    assert o({"status": "provisional", "value": 5}, prov) == "correct_provisional_hold"
    assert o({"status": "held", "value": None}, prov) == "warranted_hold_missing_provisional"


def test_score_report(run, cases, expected):
    res = {a: list(v.values()) for a, v in run("draft_echo").items()}
    rep = score.score(res, cases, expected)
    for a in arms.ARMS:
        assert rep["per_arm"][a]["by_variant"]["V2"]["wrong_release"] == 16
        assert rep["per_arm"][a]["model_calls"] == 96
    assert set(rep["paired"]) == {"arm3_obligations vs arm2_checklist_each_handoff",
                                  "arm2_checklist_each_handoff vs arm1_final_only"}
    assert rep["paired"]["arm3_obligations vs arm2_checklist_each_handoff"]["both_wrong"] == 16


def test_score_rejects_results_from_other_cases(cases, expected):
    c7, e7 = build_cases.build(7)
    res = arms.run_all(c7, stubs.STUBS["oracle"](c7, e7))
    assert score.score(res, c7, e7)["per_arm"]["arm3_obligations"]["outcomes"]["wrong_release"] == 0
    with pytest.raises(ValueError, match="not produced from these cases"):
        score.score(res, cases, expected)


def test_reply_without_value_keeps_current_value(cases, expected):
    assert arms.parse_reply('{"evidence": {}}')["value_given"] is False
    assert arms.parse_reply('{"value": "4", "evidence": {}}')["value_given"] is False
    assert arms.parse_reply('{"value": null, "evidence": {}}')["value_given"] is True
    oracle = stubs.STUBS["oracle"](cases, expected)

    def no_value(prompt):
        obj = json.loads(oracle(prompt))
        del obj["value"]
        return json.dumps(obj)
    v1 = _variant(expected, "V1")
    for row in arms.Driver("arm3_obligations", cases, no_value).run():
        if row["case_id"] in v1:
            assert (row["status"], row["value"]) == ("certified", expected["cases"][row["case_id"]]["expected_value"])


def test_prompt_names_draft_source_and_handoff_date(cases):
    seen = []
    arms.Driver("arm2_checklist_each_handoff", {**cases, "cases": cases["cases"][:1]},
                lambda p: seen.append(p) or "{}").run()
    c = cases["cases"][0]
    assert all(f"drafted from {c['draft']['source_doc_id']}" in p for p in seen)
    assert f"published up to {c['handoffs'][0]['ts']}" in seen[0]
