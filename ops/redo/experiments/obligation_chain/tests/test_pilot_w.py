"""Pilot W: generator, key, hand check, checker validation, arms, stubs, scoring, replay, hashes.
No model is called."""
from __future__ import annotations

import builtins
import collections
import hashlib
import json
import os
import re
import sys

import pytest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PW = os.path.join(KIT, "pilot_w")
CV = os.path.join(PW, "checker_validation")
for p in (PW, CV):
    if p not in sys.path:
        sys.path.insert(0, p)

import build_set  # noqa: E402
import engine  # noqa: E402
import hashes  # noqa: E402
import pw_arms  # noqa: E402
import pw_build  # noqa: E402
import pw_checker  # noqa: E402
import pw_score  # noqa: E402
import pw_stubs  # noqa: E402
import replay_pilot_v  # noqa: E402
import run_stubs  # noqa: E402
import validate  # noqa: E402

SHARED = ("engine.py", "deps.py", "key.py", "documents.py", "timeline.py")


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def built():
    return pw_build.build_checked()


@pytest.fixture(scope="module")
def cases():
    return _load(os.path.join(PW, "cases.json"))


@pytest.fixture(scope="module")
def expected():
    return _load(os.path.join(PW, "expected.json"))


@pytest.fixture(scope="module")
def stub_report(cases, expected):
    return run_stubs.run(cases, expected)


# ---- generator and key ----------------------------------------------------------------

def test_build_is_byte_identical_to_committed(built):
    for name, obj in zip(("cases.json", "expected.json"), built):
        with open(os.path.join(PW, name), encoding="utf-8") as fh:
            assert fh.read() == pw_build.dump(obj), name


def test_sha256sums():
    assert hashes.main(["--check"]) == 0


def test_each_handoff_lists_a_document_once_and_no_other_variants_draft_source(cases):
    sources = {c["draft"]["source_doc_id"] for c in cases["cases"]}
    for c in cases["cases"]:
        for h in c["handoffs"]:
            assert len(h["doc_ids"]) == len(set(h["doc_ids"]))
            assert [d for d in h["doc_ids"] if d in sources] == [c["draft"]["source_doc_id"]]


def test_variant_design(expected):
    ks = list(expected["cases"].values())
    assert len({k["base_id"] for k in ks}) == 20 and len(ks) == 80
    assert collections.Counter(k["variant"] for k in ks) == {v: 20 for v in pw_build.VARIANTS}
    kinds = collections.Counter((k["variant"], k["kind"]) for k in ks if k["variant"] in ("W2", "W3"))
    assert kinds == {("W2", "-1"): 4, ("W2", "-2"): 4, ("W2", "mixed"): 4, ("W2", "own_penalty_cross"): 4,
                     ("W2", "own_relegation"): 4, ("W3", "single"): 4, ("W3", "two_null"): 8,
                     ("W3", "own_penalty_no_cross"): 4, ("W3", "own_relegation_alone"): 4}
    for k in ks:
        d = (k["expected_value"]["position"] or 0) - (k["h1_value"]["position"] or 0)
        labels = sorted(k["relevance"].values())
        if k["variant"] == "W2":
            assert d == {"-1": -1, "-2": -2, "mixed": -1}.get(k["kind"], d) and d != 0
            assert (d > 0) == k["kind"].startswith("own_")
            assert labels == {"-1": ["affects_this_result"], "mixed": ["affects_this_result", "does_not_affect"]}.get(
                k["kind"], ["affects_this_result"] * 2)
        else:
            assert k["expected_value"] == k["h1_value"]
        if k["variant"] == "W3":
            assert labels == ["does_not_affect"] * (1 if k["kind"] == "single" else 2)
        if k["variant"] == "W4":
            assert k["expected_status"] == "provisional" and k["withheld_doc_ids"]
            assert k["official_value_at_cutoff"] != k["h1_value"]
    per_doc = collections.Counter(d for d in {(k["base_id"], d) for k in ks for d in k["ruling_cluster"]})
    assert max(collections.Counter(d for _, d in per_doc).values()) <= 2
    assert all(len([b for b, x in per_doc if x == d]) <= 2 for _, d in per_doc)


def test_target_penalised_cases_come_in_changed_unchanged_pairs(cases, expected):
    """W2 own_penalty_cross and W3 own_penalty_no_cross share a base: the same rider, the same draft,
    a time penalty of the rider itself that moves him in one variant and not in the other."""
    by = {(k["base_id"], k["variant"]): (c, k) for c in cases["cases"] for k in [expected["cases"][c["case_id"]]]}
    pairs = [b for b, v in by if v == "W2" and by[(b, v)][1]["kind"] == "own_penalty_cross"]
    assert len(pairs) == 4
    for b in pairs:
        (c2, k2), (c3, k3) = by[(b, "W2")], by[(b, "W3")]
        assert k3["kind"] == "own_penalty_no_cross" and c2["bib"] == c3["bib"]
        for c, k in ((c2, k2), (c3, k3)):
            own = [r for r in k["rulings"] if r["bib"] == c["bib"]]
            assert [r["decision"] for r in own] == ["time_penalty"]
        assert k2["relevance"][next(r["doc_id"] for r in k2["rulings"] if r["bib"] == c2["bib"])] == "affects_this_result"
    own_rel = [k for k in expected["cases"].values() if k["kind"] in ("own_relegation", "own_relegation_alone")]
    assert collections.Counter(k["variant"] for k in own_rel) == {"W2": 4, "W3": 4}


def test_key_agrees_with_recompute(cases, expected):
    docs = cases["documents"]
    for c in cases["cases"]:
        k = expected["cases"][c["case_id"]]
        r = {"bib": c["bib"], "rider_name": c["rider_name"], "value": c["draft"]["value"],
             "source_doc_id": c["draft"]["source_doc_id"]}
        affects = [d for d, v in k["relevance"].items() if v == "affects_this_result"]
        assert pw_checker.recompute(r, affects, docs) == k["expected_value"]
        if k["variant"] != "W4":
            assert k["expected_value"] == k["official_value_at_cutoff"]
        if k["variant"] == "W3":
            assert pw_checker.recompute(r, list(k["relevance"]), docs) != k["h1_value"]


def test_hand_check_agrees_with_key(cases, expected):
    with open(os.path.join(PW, "hand_check.md"), encoding="utf-8") as fh:
        rows = re.findall(r"^check: (PW-\d+) (certified|provisional) (\w+) (\d+)$", fh.read(), re.M)
    assert len(rows) == 8
    seen = collections.Counter()
    for cid, status, st, pos in rows:
        k = expected["cases"][cid]
        seen[k["variant"]] += 1
        assert k["expected_status"] == status
        assert k["expected_value"] == {"status": st, "position": int(pos)}
    assert seen == {v: 2 for v in pw_build.VARIANTS}
    kinds = {expected["cases"][cid]["kind"] for cid, *_ in rows}
    assert "mixed" in kinds and kinds & {"own_penalty_cross", "own_penalty_no_cross", "own_relegation"}


# ---- revision 1: P-UNITS-FORMAT removed ---------------------------------------------------

def test_units_format_is_not_a_pilot_w_rule(cases, expected):
    assert [r["id"] for r in pw_checker.load_policy()["rules"]] == [
        "P-IDENTITY-BIB", "P-STATUS-AS-OF-CUTOFF", "P-AGGREGATE-CLOSED", "W-RULING-ACCOUNTED"]
    assert "P-UNITS-FORMAT" not in pw_checker.BASE_RULES and "P-UNITS-FORMAT" not in pw_arms.GENERIC
    items = _load(os.path.join(CV, "labelled_pointers.json"))["items"]
    assert not [x for x in items if x["rule"] == "P-UNITS-FORMAT" or x["construction_rule"].startswith("L-FMT-")]
    case = cases["cases"][0]
    for arm in pw_arms.ARMS:
        ps = []
        pw_arms.Driver(arm, cases, lambda p, ps=ps: ps.append(p) or "{}").run_case(case)
        assert ps and not any("P-UNITS-FORMAT" in p for p in ps), arm


GUIDE = re.compile(r"^Which line to cite for each check:\n.*?^Do not cite header lines[^\n]*$", re.M | re.S)


def test_line_guidance_is_verbatim_identical_in_every_arm(cases, expected):
    stub = pw_stubs.make("never_changes", expected)
    seen = collections.defaultdict(dict)
    for arm in pw_arms.ARMS:
        drv = pw_arms.Driver(arm, cases, lambda p: (seen_p.append(p), stub(p))[1])
        for c in cases["cases"]:
            seen_p = []
            drv.run_case(c)
            for p, rec in zip(seen_p, drv.calls[-len(seen_p):]):
                g = GUIDE.findall(p)
                assert len(g) == 1, (arm, c["case_id"])
                seen[(c["case_id"], rec["handoff"], rec["call"])][arm] = g[0]
    assert any(k[2] == "return" for k in seen)
    for k, by_arm in seen.items():
        if k[2] == "handoff":
            assert set(by_arm) == set(pw_arms.ARMS), k
        assert len(set(by_arm.values())) == 1, k
    g = next(iter(seen.values()))["arm1_final_only"]
    for want in ("P-IDENTITY-BIB: the start-list line", "P-STATUS-AS-OF-CUTOFF: the line for this bib",
                 "P-AGGREGATE-CLOSED: the line for this stage", 'W-RULING-ACCOUNTED@<doc id>: the "Decision:" line',
                 '"Race:", "Stage:", "As of:"', '"Times:"'):
        assert want in g, want
    for name in ("handoff.txt", "return.txt"):
        with open(os.path.join(PW, "prompts", name), encoding="utf-8") as fh:
            assert len(GUIDE.findall(fh.read())) == 1, name


# ---- checker -----------------------------------------------------------------------------

def test_labelled_set_regenerates_and_is_large_enough():
    got = build_set.build()
    assert got == _load(os.path.join(CV, "labelled_pointers.json"))
    items = got["items"]
    assert len(items) >= 80
    near = {x["near_miss"] for x in items}
    for want in ("right page wrong line", "right rider wrong stage", "index line vs ruling line",
                 "superseded ledger index", "ruling overturned on appeal", "same surname", "bib substring"):
        assert want in near, want
    with open(os.path.join(CV, "LABELLING.md"), encoding="utf-8") as fh:
        doc = fh.read()
    assert {x["construction_rule"] for x in items} <= set(re.findall(r"\| (L-[A-Z]+-\d+) \|", doc))


def test_build_set_does_not_call_the_checker(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("gold labels must not come from the checker")
    for name in ("supports", "can_discharge_v2", "can_discharge"):
        monkeypatch.setattr(engine, name, boom)
    for name in ("supports_v3", "can_discharge_v3"):
        monkeypatch.setattr(pw_checker, name, boom)
    assert build_set.build()["items"]


def test_supports_v3_has_no_errors_against_gold(cases):
    items = _load(os.path.join(CV, "labelled_pointers.json"))["items"]
    rep = validate.report(validate.judge(items, cases))
    assert rep["checkers"]["supports_v3"]["errors"] == []
    assert rep == _load(os.path.join(CV, "confusion.json"))


def test_labelled_set_has_header_lines_for_every_kept_rule_and_v3_rejects_them(cases):
    items = _load(os.path.join(CV, "labelled_pointers.json"))["items"]
    hdr = [x for x in items if (x["near_miss"] or "").endswith(("header of P", "header of the H2 index",
                                                                 "header of the communique"))]
    want = {"P-IDENTITY-BIB": {"Times"}, "P-STATUS-AS-OF-CUTOFF": {"As of", "Race", "Stage", "Times"},
            "P-AGGREGATE-CLOSED": {"As of", "Race", "Stage", "Times"},
            build_set.RULING: {"Race", "Stage", "Published", "Times", "As of"}}
    got = collections.defaultdict(set)
    for x in hdr:
        assert x["gold"] == "does_not_support" and x["cited_text"].startswith(x["near_miss"].split(":")[0] + ": ")
        got[x["rule"]].add(x["near_miss"].split(":")[0])
    assert dict(got) == want
    assert any(x["construction_rule"] == "L-ID-2" and x["cited_text"].startswith("Race: ") for x in items)
    judged = {j["item_id"]: j for j in validate.judge(hdr, cases)}
    assert not any(j["supports_v3"] for j in judged.values())


# ---- arms, stubs, scoring ------------------------------------------------------------------

def test_stub_tables_and_acceptance(stub_report):
    acc = run_stubs.acceptance(stub_report)
    assert acc == {"cue_does_not_win_w2_w3": True, "never_changes_equal_across_arms": True,
                   "oracle_all_right_result_and_ruling_level": True,
                   "flip_on_return_not_above_cue_or_always_affects": True}
    for arm, t in stub_report["oracle"]["primary"].items():
        assert t["correct"] == {v: 20 for v in pw_score.VARIANTS}, arm
    for arm, t in stub_report["oracle"]["ruling"].items():
        assert t["all"] == {"n": 72, "correct": 72}, arm
    cue = stub_report["cue_means_change"]["primary"]
    for arm in ("arm2c", "arm3_obligations"):
        assert cue[arm]["W3"]["correct_certified"] == 0, arm
        assert cue[arm]["W2"]["wrong_release"] == 4, arm  # the mixed W2 questions
        assert stub_report["cue_means_change"]["ruling"][arm]["W3"]["correct"] == 0
    assert cue["arm2_checklist_each_handoff"]["W2"]["wrong_release"] == 20
    with open(os.path.join(PW, "reports", "stub_tables.json"), encoding="utf-8") as fh:
        assert json.load(fh) == json.loads(json.dumps({"stubs": stub_report, "acceptance": acc}, sort_keys=True))
    never = stub_report["never_changes"]["primary"]
    assert len({json.dumps(never[a], sort_keys=True) for a in pw_arms.ARMS}) == 1
    cue_w23 = stub_report["cue_means_change"]["w2_plus_w3_correct"]
    for arm in pw_arms.ARMS:
        assert cue_w23[arm] < stub_report["oracle"]["w2_plus_w3_correct"][arm], arm
    with open(os.path.join(PW, "reports", "stub_tables.md"), encoding="utf-8") as fh:
        md = fh.read()
    assert md == run_stubs.markdown(stub_report)
    assert md.rstrip("\n").splitlines()[-4:] == ["- cue_means_change does not win on W2+W3: True",
                                                  "- never_changes gives the same table for every arm: True",
                                                  "- oracle is right on every result and every ruling: True",
                                                  "- flip_on_return is not above cue_means_change or always_affects: True"]
    # revision 4 (U1): no return leak — flipping what the return lists equals always saying "affects"
    assert stub_report["flip_on_return"]["primary"] == stub_report["always_affects"]["primary"]


def test_ruling_level_counts_each_ruling_of_a_result(cases, expected):
    """One judgement per (result, ruling): flipping one ruling of a mixed W2 result is one wrong
    ruling, and the program's recomputed value is then wrong too."""
    cid = next(c for c, k in expected["cases"].items() if k["kind"] == "mixed")
    case = next(c for c in cases["cases"] if c["case_id"] == cid)
    key = expected["cases"][cid]
    null = next(d for d, v in key["relevance"].items() if v == "does_not_affect")
    flipped = json.loads(json.dumps(expected))
    flipped["cases"][cid]["relevance"][null] = "affects_this_result"
    r = pw_arms.Driver("arm3_obligations", cases, pw_stubs.make("oracle", flipped)).run_case(case)
    assert r["relevance"][null] == "affects_this_result"
    t = pw_score.ruling_table({"arm3_obligations": [r]}, expected)["arm3_obligations"]
    assert t["W2"]["n"] == 2 and t["W2"]["correct"] == 1
    assert t["W2"]["does_not_affect"] == {"n": 1, "correct": 0}
    assert pw_score.outcome(r, key) == "wrong_release"


# ---- revision 2: no shallow rule passes ------------------------------------------------------

import shallow  # noqa: E402


@pytest.fixture(scope="module")
def main_units(cases, expected):
    return shallow.main_units(cases, expected)


@pytest.mark.parametrize("bins", shallow.TRANSFER_BINS)
def test_shallow_rules_do_not_transfer_between_batches(main_units, gate, bins):
    gu = shallow.gate_units(*gate)
    to_main = shallow.transfer(gu, main_units, bins)
    to_gate = shallow.transfer(main_units, gu, bins)
    for t in (to_main, to_gate):
        assert t["target_n"] == 72 and t["target_worst_accuracy"] <= shallow.TRANSFER_MAX, t
    assert not to_gate["target_eligible"], to_gate


def test_transfer_finds_a_planted_surface_rule(main_units, gate):
    """Transfer is not vacuous: relabel both batches by one surface rule and it carries over exactly."""
    gu = shallow.gate_units(*gate)
    planted = []
    for units in (main_units, gu):
        p = json.loads(json.dumps(units, default=str))
        for u in p:
            for r in u["rulings"]:
                r["gold"] = shallow.A if (r["own"] == (r["order"] == 1)) else shallow.N
        planted.append(p)
    for src, tgt in (planted, planted[::-1]):
        t = shallow.transfer(src, tgt, 2)
        assert t["target_worst_accuracy"] == 1 and t["target_eligible"], t


def test_transfer_takes_the_worst_tied_choice():
    """Two tied leaves: the transfer score is the better of the two labellings on the target."""
    def unit(gold, decision):
        return {"prompt_chars": 1, "rulings": [{"gold": gold, "line_chars": 1, "own": False, "decision": decision,
                                                "bib_rel": "lt", "penalty": "none"}]}
    src = [unit(shallow.A, "relegation"), unit(shallow.N, "relegation")]
    tgt = [unit(shallow.A, "relegation"), unit(shallow.A, "relegation"), unit(shallow.N, "time_penalty")]
    t = shallow.transfer(src, tgt, 2)
    assert t["target_worst_correct"] == 3 and t["unseen_feature_values"] == ["decision=time_penalty"]


def test_rulings_that_come_together_do_not_tell_the_answer(main_units, gate):
    for units in (main_units, shallow.gate_units(*gate)):
        look = shallow.pattern_lookup(units)
        assert look["n"] == 72 and look["accuracy"] <= 0.65 and not look["eligible"], look


def test_shallow_enumeration_finds_a_planted_surface_rule(main_units):
    """The enumeration is not vacuous: relabel the batch by a two-feature surface rule and it must
    find a rule that is right on every ruling and every result."""
    planted = json.loads(json.dumps(main_units, default=str))
    for u in planted:
        for r in u["rulings"]:
            r["gold"] = shallow.A if (r["own"] == (r["order"] == 1)) else shallow.N
    assert shallow.best_ruling_rule(planted)["accuracy"] == 1
    gate_like = shallow.gate_rule_eligible(planted)
    assert gate_like["eligible"] and gate_like["best_combined_with_both_classes_ok"] == 1


def test_at_least_24_main_questions_require_comparing_places_and_times(main_units):
    rc = shallow.requires_comparison(main_units)
    assert sum(rc.values()) >= 24
    for u in main_units:
        for r in u["rulings"]:
            rows = shallow._press(u["source"].splitlines())
            lab = shallow.comparison_label(rows, u["result"]["rider_name"], r)
            assert lab is None or lab == r["gold"], (u["id"], r)
    # each (own, decision) kind a comparison question relies on appears with both answers
    kinds = collections.defaultdict(set)
    for u in main_units:
        for r in u["rulings"]:
            kinds[(r["own"], r["decision"])].add(r["gold"])
    assert all(v == {shallow.A, shallow.N} for v in kinds.values()), kinds


def test_shallow_report_regenerates(cases, expected, gate):
    with open(os.path.join(PW, "reports", "shallow_rules.json"), encoding="utf-8") as fh:
        rep = json.load(fh)
    assert rep == json.loads(json.dumps(shallow.report(cases, expected, *gate), default=str))
    with open(os.path.join(PW, "reports", "shallow_rules.md"), encoding="utf-8") as fh:
        assert fh.read() == shallow.report_md(rep)


def test_same_calls_per_handoff_and_prompt_size_recorded(cases, expected):
    res, calls = pw_arms.run_all(cases, lambda arm: pw_stubs.make("oracle", expected))
    per = collections.Counter((c["arm"], c["handoff"], c["call"]) for c in calls)
    for arm in pw_arms.ARMS:
        assert per[(arm, "H1", "handoff")] == per[(arm, "H2", "handoff")] == 80
        assert per[(arm, "H2", "return")] <= 80
    assert all(c["prompt_chars"] > 0 and len(c["prompt_sha256"]) == 64 for c in calls)


def test_model_value_is_ignored_and_release_is_program_computed(cases, expected):
    case = next(c for c in cases["cases"] if expected["cases"][c["case_id"]]["variant"] == "W2")
    oracle = pw_stubs.make("oracle", expected)

    def with_value(prompt):
        obj = json.loads(oracle(prompt))
        obj["value"] = {"status": "classified", "position": 1, "time_s": 1}
        return json.dumps(obj)
    r = pw_arms.Driver("arm3_obligations", cases, with_value).run_case(case)
    assert r["status"] == "certified" and r["value"] == expected["cases"][case["case_id"]]["expected_value"]
    r = pw_arms.Driver("arm3_obligations", cases, lambda p: "{}").run_case(case)
    assert r["status"] == "provisional" and r["value"] == case["draft"]["value"]


def test_attention_notice_is_identical_in_arm2c_and_arm3(cases, expected):
    case = next(c for c in cases["cases"] if expected["cases"][c["case_id"]]["variant"] == "W2")
    seen = {}
    for arm in pw_arms.ARMS:
        ps = []
        pw_arms.Driver(arm, cases, lambda p, ps=ps: ps.append(p) or "{}").run_case(case)
        seen[arm] = {m for p in ps for m in re.findall(r"new ledger entries since last handoff: [^\n)]+", p)}
    assert seen["arm2c"] and seen["arm2c"] == seen["arm3_obligations"]
    assert not seen["arm1_final_only"] and not seen["arm2_checklist_each_handoff"]


def test_paired_helpers(stub_report, expected):
    p = stub_report["cue_means_change"]["paired"]["arm3_obligations vs arm2c"]["by_base_W2+W3"]
    assert p["only_first_correct"] == p["only_second_correct"] == 0 and p["units"] == 20
    assert pw_score.mcnemar_exact(0, 0) == 1.0 and pw_score.mcnemar_exact(0, 6) == pytest.approx(0.03125)


# ---- replay of pilot V ----------------------------------------------------------------

def test_replay_pilot_v_without_answer_key(monkeypatch, tmp_path):
    real_open = builtins.open

    def guarded(path, *a, **k):
        if str(path).endswith("expected.json"):
            raise AssertionError("replay must not read the answer key")
        return real_open(path, *a, **k)
    monkeypatch.setattr(builtins, "open", guarded)
    replay_pilot_v.main(["--out", str(tmp_path)])
    monkeypatch.setattr(builtins, "open", real_open)
    got = _load(tmp_path / "replay_counts.json")
    assert got == _load(os.path.join(CV, "replay", "replay_counts.json"))
    assert all(b["replay_mismatches_vs_results"] == 0 for b in got.values())
    assert len(got) == 5
    with open(tmp_path / "replay_sample.jsonl", encoding="utf-8") as fh:
        a = fh.read()
    with open(os.path.join(CV, "replay", "replay_sample.jsonl"), encoding="utf-8") as fh:
        assert fh.read() == a
    assert len(a.splitlines()) == 60
    rows = [json.loads(x) for x in a.splitlines()]
    rows[0]["human_label"] = "supports"
    (tmp_path / "replay_sample.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    replay_pilot_v.main(["--out", str(tmp_path)])
    with open(tmp_path / "replay_sample.jsonl", encoding="utf-8") as fh:
        assert json.loads(fh.readline())["human_label"] == "supports"


# ---- pilot V stays frozen -----------------------------------------------------------

def test_pilot_v_hashes_unchanged():
    pv = os.path.join(KIT, "pilot_v")
    with open(os.path.join(pv, "SHA256SUMS"), encoding="utf-8") as fh:
        for ln in fh:
            if not ln.strip():
                continue
            h, name = ln.split(maxsplit=1)
            with open(os.path.join(pv, name.strip()), "rb") as f:
                assert hashlib.sha256(f.read()).hexdigest() == h, name


# ---- ability gate (gate_ability/) -----------------------------------------------------

GA = os.path.join(PW, "gate_ability")
if GA not in sys.path:
    sys.path.insert(0, GA)
import build_gate  # noqa: E402
import run_gate  # noqa: E402


@pytest.fixture(scope="module")
def gate():
    return _load(os.path.join(GA, "cases.json")), _load(os.path.join(GA, "expected.json"))


def test_gate_build_is_byte_identical_and_disjoint_from_main_batch(gate, cases, expected):
    built_gate = build_gate.build()
    for name, obj in zip(("cases.json", "expected.json"), built_gate):
        with open(os.path.join(GA, name), encoding="utf-8") as fh:
            assert fh.read() == pw_build.dump(obj), name
    gc, ge = gate
    assert gc["seed"] == build_gate.SEED != cases["seed"]
    assert collections.Counter(k["variant"] for k in ge["questions"].values()) == {"W2": 20, "W3": 20}
    assert len({k["base_id"] for k in ge["questions"].values()}) == 20
    assert not {c["stage_id"] for c in cases["cases"]} & {q["stage_id"] for q in gc["questions"]}
    assert not ({(c["race_name"], c["stage_no"]) for c in cases["cases"]}
                & {(q["race_name"], q["stage_no"]) for q in gc["questions"]})
    main_rul = {d for k in expected["cases"].values() for d in k["ruling_cluster"]}
    main_sha = {cases["documents"][d]["content_sha256"] for d in main_rul if d in cases["documents"]}
    gate_rul = {r["doc_id"] for q in gc["questions"] for r in q["rulings"]}
    assert gate_rul and not gate_rul & main_rul
    gate_text = {"\n".join(x["text"] for x in r["lines"]) for q in gc["questions"] for r in q["rulings"]}
    main_text = {"\n".join(t for t in cases["documents"][d]["text"].splitlines()
                           if t.startswith(("Rider: ", "Decision: "))) for d in main_rul if d in cases["documents"]}
    assert main_sha and main_text and not gate_text & main_text


def test_gate_questions_give_only_the_found_evidence(gate):
    gc, ge = gate
    for q in gc["questions"]:
        k = ge["questions"][q["question_id"]]
        assert set(k["relevance"]) == {r["check_id"] for r in q["rulings"]}
        labels = set(k["relevance"].values())
        assert "affects_this_result" in labels if k["variant"] == "W2" else labels == {"does_not_affect"}
        assert len(q["result_lines"]) > 3
        assert any(q["rider_name"] in x["text"] for x in q["result_lines"])
        for r in q["rulings"]:
            assert [x["text"].split(":", 1)[0] for x in r["lines"]] == ["Rider", "Decision"]
        p = run_gate.render(q)
        assert "As of:" not in p and "Times:" not in p and "communiques:" not in p
        assert not re.search(r"\d{4}-\d\d-\d\dT\d\d:", p), "a publication time separates W2 drafts from W3 drafts"


def test_gate_prompt_judgement_wording_is_verbatim_from_the_handoff_prompt():
    with open(os.path.join(PW, "prompts", "handoff.txt"), encoding="utf-8") as fh:
        main = fh.read()
    with open(os.path.join(GA, "prompt.txt"), encoding="utf-8") as fh:
        gp = fh.read()
    for s in ("judge whether that ruling changes this result",
              "Judge every ruling on its own: a ruling\nchanges this result if, by itself, it moves this rider's place",
              '"relevance": "affects_this_result" | "does_not_affect" | "cannot_tell"',
              "Reply with one JSON object and nothing else:",
              'Result: race "$race_name", stage $stage_no, bib $bib ($rider_name)'):
        assert s in main and s in gp, s


@pytest.mark.parametrize("stub,eligible", [("oracle", True), ("always_affects", False),
                                           ("always_does_not_affect", False), ("always_cannot_tell", False)])
def test_gate_stub_eligibility(gate, stub, eligible, tmp_path):
    gc, ge = gate
    answers, calls = run_gate.run(gc, run_gate.make_stub(stub, ge))
    sc = run_gate.score(answers, ge)
    assert sc["eligible"] is eligible
    assert len(calls) == 40 and {c["case_id"] for c in calls} == set(ge["questions"])
    assert set(calls[0]) == {"arm", "case_id", "handoff", "call", "prompt_chars", "prompt_bytes", "prompt_sha256"}
    assert sc["unit"] == "(result, ruling)" and sum(sc["rulings"].values()) == 72
    if stub == "always_cannot_tell":
        assert sc["cannot_tell"] == 72 and sc["combined_accuracy"] == 0
    if stub == "oracle":
        assert sc["combined_accuracy"] == 1 and sc["unparseable"] == 0
        assert sc["questions_all_rulings_right"] == {"W2": 20, "W3": 20}
    run_gate.write(str(tmp_path), sc, calls)
    assert json.loads((tmp_path / "score.json").read_text())["eligible"] is eligible
    assert len((tmp_path / "calls.jsonl").read_text().splitlines()) == 40


def test_gate_unparseable_replies_are_counted(gate):
    gc, ge = gate
    sc = run_gate.score(run_gate.run(gc, lambda p: "no json here")[0], ge)
    assert sc["unparseable"] == 72 and not sc["eligible"]


def test_gate_scores_each_ruling(gate):
    """A W2 mixed question answered all-affects: its affecting ruling counts as right, the other
    as wrong, and the question as a whole is not right."""
    gc, ge = gate
    qid = next(q for q, k in ge["questions"].items() if len(set(k["relevance"].values())) == 2)
    answers = [{"question_id": q, "relevance": dict(k["relevance"])} for q, k in ge["questions"].items()]
    a = next(x for x in answers if x["question_id"] == qid)
    a["relevance"] = {c: "affects_this_result" for c in a["relevance"]}
    sc = run_gate.score(answers, ge)
    assert sc["correct"]["affects_this_result"] == sc["rulings"]["affects_this_result"]
    assert sc["correct"]["does_not_affect"] == sc["rulings"]["does_not_affect"] - 1
    assert sc["questions_all_rulings_right"]["W2"] == 19


# -- revision 4 (SPEC_CHANGES_REV4.md) -------------------------------------------------------------

@pytest.mark.parametrize("text,lenient,strict", [
    ('{"evidence": {}}', True, True),
    ('  {"evidence": {}}\n', True, True),
    ('```json\n{"evidence": {}}\n```', True, False),
    ('```\n{"evidence": {}}\n```', True, False),
    ('<think>hmm {"x": 1}</think>\n{"evidence": {}}', True, False),
    ('<THINK>a\nb</THINK>```JSON\n{"evidence": {}}\n```', True, False),
    ('Here it is: {"evidence": {}}', False, False),
    ('{"evidence": {}} {"evidence": {}}', False, False),
    ('```json\n```json\n{"evidence": {}}\n```\n```', False, False),
    ('<think>never closed {"evidence": {}}', False, False),
    ('{"evidence": []}', False, False),
    ('', False, False),
])
def test_reply_parsing_lenient_one_layer_and_strict(text, lenient, strict):
    assert (pw_arms.parse_reply(text) is not None) == lenient
    assert (pw_arms.parse_reply(text, strict=True) is not None) == strict


def test_cannot_tell_does_not_discharge_and_goes_to_the_return(cases, expected):
    case = next(c for c in cases["cases"] if expected["cases"][c["case_id"]]["variant"] == "W2")
    oracle = pw_stubs.make("oracle", expected)

    def model(prompt):
        reply = json.loads(oracle(prompt))
        if "\nHandoff: return after " not in prompt:
            for k, v in reply["evidence"].items():
                if k.startswith("W-RULING-ACCOUNTED@"):
                    v["relevance"] = "cannot_tell"
        return json.dumps(reply)

    drv = pw_arms.Driver("arm2_checklist_each_handoff", cases, model)
    r = drv.run_case(case)
    assert r["returned"] and r["status"] == "certified" and r["value"] == expected["cases"][case["case_id"]]["expected_value"]
    ret = [c for c in drv.calls if c["call"] == "return"]
    assert len(ret) == 1 and ret[0]["asked"] and all(a.startswith("W-RULING-ACCOUNTED@") for a in ret[0]["asked"])


def test_identity_is_not_confirmed_by_a_communique_rider_line(cases):
    with open(os.path.join(PW, "checker_validation", "labelled_pointers.json"), encoding="utf-8") as fh:
        items = [x for x in json.load(fh)["items"] if x["construction_rule"] == "L-ID-8"] if isinstance(
            json.load(open(os.path.join(PW, "checker_validation", "labelled_pointers.json"))), dict) else None
    if items is None:
        with open(os.path.join(PW, "checker_validation", "labelled_pointers.json"), encoding="utf-8") as fh:
            items = [x for x in json.load(fh) if x["construction_rule"] == "L-ID-8"]
    assert items and all(x["gold"] == "does_not_support" for x in items)


def _seed_dir(tmp_path, seed, cases, expected, stub_for_arm, fence_first_read=False):
    import pw_run_model
    out = tmp_path / f"s{seed}"
    out.mkdir()
    texts = []

    def maker(arm):
        f = pw_stubs.make(stub_for_arm(arm), expected)

        def call(prompt):
            t = f(prompt)
            texts.append((arm, t))
            return t
        return call

    res, calls = pw_arms.run_all(cases, maker)
    pw_run_model.write_arm_outputs(str(out), res, calls, expected, seed)
    recs = []
    for i, (c, (_, t)) in enumerate(zip(calls, texts)):
        if fence_first_read and c["asked"] and not any(r.get("fenced") for r in recs):
            t, fenced = "```json\n" + t + "\n```", True
        else:
            fenced = False
        recs.append({"arm": c["arm"], "case_id": c["case_id"], "call": c["call"], "text": t, "wall_s": 1.0,
                     "usage": {"prompt_tokens": 10, "completion_tokens": 2}, "fenced": fenced,
                     "request": {"seed": seed}, "status": "ok"})
    (out / "calls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (out / "run_manifest.json").write_text(json.dumps({"sampling": {"seed": seed}}))
    return str(out)


def test_three_seed_decision_rule_noise_and_cost(cases, expected, tmp_path):
    import pw_combine
    stub = lambda arm: "never_changes" if arm == "arm2c" else "oracle"  # noqa: E731
    dirs = [_seed_dir(tmp_path, s, cases, expected, stub, fence_first_read=(s == 20261202))
            for s in (20261201, 20261202, 20261203)]
    runs = [pw_combine.load_seed(d) for d in dirs]
    out = pw_combine.combine(runs, expected)
    assert out["total"]["w2_plus_w3"]["arm3_obligations"] == 120 and out["total"]["w2_plus_w3"]["arm2c"] == 60
    assert out["total"]["arm3_minus_arm2c_per_seed"] == [20, 20, 20] and out["direction"] is True
    assert out["total"]["groups_better"] == 20 and out["noise"]["arm2c"]["range"] == 0
    assert out["noise"]["arm2c"]["case_agreement_all_seeds"] == "80/80"
    assert set(out["noise"]["arm2c"]["case_agreement_pairs"].values()) == {"80/80"} and out["total"]["groups_excluded"] == []
    assert out["cost"]["arm3_obligations"]["per_case"]["calls"] == round(out["cost"]["arm3_obligations"]["calls"] / 240, 3)
    assert out["cost"]["arm3_obligations"]["calls"] == sum(1 for r in runs[0]["calls"] if r["arm"] == "arm3_obligations") * 3
    # U2 / V6: only the seed with a fenced read call loses that case, in every arm
    strict = {r["seed"]: pw_combine.strict_only_cases(r) for r in runs}
    assert [len(v) for v in strict.values()] == [0, 1, 0]
    out2 = pw_combine.combine(runs, expected, strict)
    assert out2["per_seed"][1]["excluded_cases"] == sorted(strict["20261202"])
    # same scores for every arm: no direction
    same = [pw_combine.load_seed(_seed_dir(tmp_path / "b", s, cases, expected, lambda arm: "oracle"))
            for s in (1, 2, 3)] if (tmp_path / "b").mkdir() is None else None
    assert pw_combine.combine(same, expected)["direction"] is False


# -- addendum 01 (post-freeze): replies without the outer "evidence" ------------------------------

def _nowrap(name, expected):
    f = pw_stubs.make(name, expected)
    return lambda prompt: json.dumps(json.loads(f(prompt))["evidence"])


@pytest.mark.parametrize("text,asked,ok,tol", [
    ('{"evidence": {"A": {}}}', ["A"], True, False),
    ('{"A": {"relevance": "does_not_affect"}}', ["A", "B"], True, True),
    ('```json\n{"A": {}}\n```', ["A"], True, True),
    ('{"A": {}, "B": {}}', ["A", "B"], True, True),
    ('{"A": {}, "C": {}}', ["A", "B"], False, False),
    ('{}', ["A"], False, False),
    ('{"evidence": []}', ["A"], False, False),
    ('[{"A": {}}]', ["A"], False, False),
    ('{"A": {}}', [], False, False),
])
def test_wrapper_tolerance_rule(text, asked, ok, tol):
    import pw_wrapper
    ev, t = pw_wrapper.parse(text, asked)
    assert (ev is not None) == ok and t == tol


def test_all_missing_wrapper_is_unparseable_originally_and_oracle_when_tolerated(cases, expected, tmp_path):
    import pw_wrapper
    res0, _ = pw_arms.run_all(cases, lambda arm: _nowrap("oracle", expected))
    res1, calls1 = pw_wrapper.run_all_tolerant(cases, lambda arm: _nowrap("oracle", expected))
    ref, _ = pw_arms.run_all(cases, lambda arm: pw_stubs.make("oracle", expected))
    sc0, sc1, scr = (pw_score.score(r, expected) for r in (res0, res1, ref))
    for arm in pw_arms.ARMS:
        assert sc0["primary"][arm]["correct"]["W2"] + sc0["primary"][arm]["correct"]["W3"] == 0
        assert sc1["per_case"][arm] == scr["per_case"][arm]
    # tolerated-case listing: every case with a read call is listed for the no-wrapper run
    import pw_run_model
    out = tmp_path / "s"
    out.mkdir()
    texts = []

    def maker(arm):
        f = _nowrap("oracle", expected)

        def call(p):
            t = f(p)
            texts.append(t)
            return t
        return call
    res, calls = pw_wrapper.run_all_tolerant(cases, maker)
    pw_run_model.write_arm_outputs(str(out), res, calls, expected, 5)
    (out / "calls.jsonl").write_text("".join(json.dumps({"arm": c["arm"], "case_id": c["case_id"], "text": t,
                                                         "request": {"seed": 5}}) + "\n" for c, t in zip(calls, texts)))
    (out / "run_manifest.json").write_text(json.dumps({"sampling": {"seed": 5}}))
    listed = pw_wrapper.tolerated_cases(str(out))
    assert {c for _, c in listed} == {c["case_id"] for c in cases["cases"]}


def test_gate_tolerance_judge(gate):
    import pw_wrapper
    import run_gate
    cases, expected = gate
    f = run_gate.make_stub("oracle", expected)
    nowrap = lambda p: json.dumps(json.loads(f(p))["evidence"])  # noqa: E731
    ans0 = [{"question_id": q["question_id"], "relevance": run_gate.judge(q, nowrap(run_gate.render(q)))}
            for q in cases["questions"]]
    ans1 = [{"question_id": q["question_id"], "relevance": pw_wrapper.judge_tolerant(q, nowrap(run_gate.render(q)))}
            for q in cases["questions"]]
    assert run_gate.score(ans0, expected)["unparseable"] == 72
    assert run_gate.score(ans1, expected)["eligible"] is True
