"""Synthetic tests for the routing-baseline (two-stage offline escalation) analysis.

All fixture values are synthetic toy integers.  No model is called and no private
data root is read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.analysis import routing_baseline_analysis as RA  # noqa: E402


def make_claims(n: int = 2) -> list[dict]:
    return [{
        "id": f"c{i:02d}",
        "label": f"Synthetic row {i} apps (goals)",
        "template_line": f"- Synthetic row {i} apps (goals):",
        "answer": {"kind": "integer_pair", "components": {"apps": 20 + i, "goals": i}, "display": f"{20 + i} ({i})"},
    } for i in range(1, n + 1)]


def render(claims: list[dict], state: str) -> str:
    lines = ["# synthetic report", ""]
    for c in claims:
        comp = c["answer"]["components"]
        if state == "missing":
            continue
        val = {
            "correct": f"{comp['apps']} ({comp['goals']})",
            "wrong": f"{comp['apps'] + 1} ({comp['goals']})",
            "blank": "____",
            "parse_error": "not a synthetic number pair",
        }[state]
        lines.append(f"{c['template_line']} {val}")
    return "\n".join(lines) + "\n"


def cell(full: bool, wall: float, *, fdet: bool = False, host: str = "1003", infra: bool = False) -> dict:
    return {"full_correct": full, "full_correct_v2": full, "wall_s": wall, "fdet": fdet,
            "fdet_reasons": ["blank_line"] if fdet else [], "infra_void": infra, "host": host,
            "line_counts": {k: 0 for k in RA.LINE_STATES}, "missing_lines": 0, "lines_total": 2,
            "stop_reason": "complete", "context_exhausted": False, "context_field_present": True,
            "truncation_events_bytes": 0, "turns": 3, "input_tokens": 10, "output_tokens": 5,
            "model_s": wall / 2, "tool_s": wall / 4}


SWITCH = {"1003": 10.0, "1004": 10.0}


# --------------------------------------------------------------------------- 每格量測與 F_det


@pytest.mark.parametrize("state,expect", [
    ("correct", []), ("wrong", []), ("blank", ["blank_line"]), ("missing", ["blank_line"]),
    ("parse_error", ["parse_error"]),
])
def test_fdet_from_report(state, expect):
    claims = make_claims()
    c = RA.build_cell(c0_done={"rc": 0, "wall_s": 5.0, "usage": {"input": 7, "output": 3}}, a_cell={}, a_done={},
                      report_text=render(claims, state), claims=claims, session=None, session_files=0)
    assert [r for r in c["fdet_reasons"] if r != "structure_check_failed"] == expect
    assert c["full_correct"] is (state == "correct")
    assert c["input_tokens"] == 7 and c["output_tokens"] == 3
    assert c["context_field_present"] is False and c["model_s"] is None


def test_fdet_timeout_context_structure():
    claims = make_claims()
    sess = RA.session_stats([json.dumps({"type": "message", "message": {"role": "user"}}),
                             "Context size has been exceeded"])
    c = RA.build_cell(c0_done={"rc": "timeout", "wall_s": 600.0}, a_cell={}, a_done={},
                      report_text=render(claims, "correct"), claims=claims, session=sess, session_files=1)
    assert "timeout" in c["fdet_reasons"] and "context_exhausted" in c["fdet_reasons"]
    base = dict(c, timeout=False, context_exhausted=False, structure_failed_lines=1)
    assert RA.fdet_reasons(base) == ["structure_check_failed"]
    assert RA.fdet_reasons(dict(base, structure_failed_lines=0)) == []


def test_session_stats_timing_turns_truncation():
    rows = [
        {"type": "message", "timestamp": 100.0, "message": {"role": "user"}},
        {"type": "message", "timestamp": 104.0, "message": {"role": "assistant", "stopReason": "toolUse"}},
        {"type": "message", "timestamp": 105.5, "message": {"role": "toolResult", "details": {"truncation": {"truncatedBy": "bytes"}}}},
        {"type": "message", "timestamp": 110.0, "message": {"role": "assistant", "stopReason": "stop"}},
    ]
    s = RA.session_stats([json.dumps(r) for r in rows] + ["{bad"])
    assert s["turns"] == 2 and s["stop_reason"] == "stop"
    assert s["truncation_events_bytes"] == 1 and s["malformed_lines"] == 1
    assert s["model_s"] == pytest.approx(4.0 + 4.5) and s["tool_s"] == pytest.approx(1.5)
    rows[1].pop("timestamp")
    assert RA.session_stats([json.dumps(r) for r in rows])["model_s"] is None


# --------------------------------------------------------------------------- 衍生量


def two_group_cells():
    # g1: small r1 F_det (large full), r2 small full.  g2: small r1 wrong untriggered, large full (false pass).
    return {
        ("m09", "g1", 1): cell(False, 10, fdet=True), ("m27", "g1", 1): cell(True, 40),
        ("m09", "g1", 2): cell(True, 10), ("m27", "g1", 2): cell(True, 40),
        ("m09", "g2", 1): cell(False, 10, host="1004"), ("m27", "g2", 1): cell(True, 40, host="1004"),
        ("m09", "g2", 2): cell(True, 10, host="1004"), ("m27", "g2", 2): cell(False, 40, host="1004"),
    }


def test_pair_derived_quantities():
    cells = two_group_cells()
    rows = RA.pair_rows(cells, ["g1", "g2"], "m09", "m27", {"g1": "1003", "g2": "1004"})
    st = RA.pair_stats(rows, SWITCH)
    assert st["escalation_rate_e"] == {"numerator": 1, "denominator": 4, "value": 0.25}
    assert st["p_large_full_given_small_fdet"]["value"] == 1.0
    assert st["false_pass_over_all_drafts"] == {"numerator": 1, "denominator": 4, "value": 0.25}
    assert st["false_pass_over_untriggered_drafts"] == {"numerator": 1, "denominator": 3, "value": 1 / 3}
    assert st["expected_full_correct_two_stage"]["numerator"] == 3
    assert st["expected_full_correct_direct_large"]["numerator"] == 3
    assert st["expected_full_correct_small"]["numerator"] == 2
    assert st["two_stage_minus_large_per_group"]["mean"] == 0.0
    assert st["large_minus_small_per_group"]["mean"] == 0.5
    # two-stage wall = 4*10 + 40 (one escalation) + S on host 1003 only
    assert st["wall_s"]["switch_cost_s"] == 10.0
    assert st["wall_ratio"]["point"] == pytest.approx((80 + 10) / 160)


def test_break_even_formula():
    rows = [{"wall_small": 20.0, "wall_large": 80.0, "escalated": 0, "host": "1003"}] * 5
    be = RA.break_even(rows, SWITCH, 1.0)
    # 1 - 10/40 - 20/(10*40)
    assert be["value"] == pytest.approx(1 - 0.25 - 0.05)
    assert RA.break_even(rows, SWITCH, 0.8)["value"] == pytest.approx(0.8 - 0.25 - 0.05)
    neg = RA.break_even([{"wall_small": 90.0, "wall_large": 80.0, "escalated": 0, "host": "1003"}], SWITCH)
    assert neg["value"] < 0 and neg["note"]
    assert RA.break_even([{"wall_small": 1.0, "wall_large": 0.0}], SWITCH)["value"] is None


def test_ratio_has_numerator_and_denominator_and_zero_den():
    assert RA.ratio(0, 0) == {"numerator": 0, "denominator": 0, "value": None}


def test_escalation_boundaries():
    cells = {}
    for g in ("a", "b"):
        for r in (1, 2):
            cells[("m09", g, r)] = cell(False, 10, fdet=True)
            cells[("m27", g, r)] = cell(False, 30)
    rows = RA.pair_rows(cells, ["a", "b"], "m09", "m27", {"a": "1003", "b": "1003"})
    st = RA.pair_stats(rows, SWITCH)
    assert st["escalation_rate_e"]["value"] == 1.0
    assert st["false_pass_over_untriggered_drafts"]["value"] is None  # 0/0 → 無法計算
    for k in list(cells):
        if k[0] == "m09":
            cells[k] = cell(True, 10)
    st0 = RA.pair_stats(RA.pair_rows(cells, ["a", "b"], "m09", "m27", {"a": "1003", "b": "1003"}), SWITCH)
    assert st0["escalation_rate_e"]["value"] == 0.0
    assert st0["p_large_full_given_small_fdet"]["value"] is None
    assert st0["wall_s"]["switch_cost_s"] == 0.0


def test_bootstrap_ci_and_permutation_deterministic():
    cells = {}
    groups = [f"g{i}" for i in range(12)]
    for i, g in enumerate(groups):
        for r in (1, 2):
            cells[("m09", g, r)] = cell(i % 3 == 0, 10.0 + i, fdet=(i % 3 != 0))
            cells[("m27", g, r)] = cell(True, 50.0 + i)
    hosts = {g: ("1003" if i % 2 == 0 else "1004") for i, g in enumerate(groups)}
    rows = RA.pair_rows(cells, groups, "m09", "m27", hosts)
    a = RA.pair_stats(rows, SWITCH)
    b = RA.pair_stats(rows, SWITCH)
    assert a == b
    ci = a["wall_ratio"]["ci95"]
    assert ci["lower"] <= a["wall_ratio"]["point"] <= ci["upper"]
    ls = a["large_minus_small_per_group"]
    assert ls["ci95"]["lower"] <= ls["mean"] <= ls["ci95"]["upper"]
    assert ls["permutation"]["p"] < 0.05
    assert a["two_stage_minus_large_per_group"]["mean"] == 0.0


# --------------------------------------------------------------------------- 三選一


def stats(diff=(0.0, -0.05, 0.05), ratio=(0.6, 0.5, 0.7), ls=(0.5, 0.001)):
    return {"two_stage_minus_large_per_group": {"mean": diff[0], "ci95": {"lower": diff[1], "upper": diff[2]}},
            "wall_ratio": {"point": ratio[0], "ci95": {"lower": ratio[1], "upper": ratio[2]}},
            "large_minus_small_per_group": {"mean": ls[0], "permutation": {"p": ls[1]}},
            "escalation_rate_e": {"numerator": 1, "denominator": 2}}


def test_decide_confirm():
    assert RA.decide(stats(), 60)["decision"] == RA.DECISION_CONFIRM


@pytest.mark.parametrize("kw", [
    {"diff": (0, -0.2, 0.1)}, {"ratio": (0.81, 0.5, 0.85)}, {"ratio": (0.7, 0.5, 0.90)},
    {"ls": (0.19, 0.001)}, {"ls": (0.5, 0.05)},
])
def test_decide_confirm_each_condition_required(kw):
    assert RA.decide(stats(**kw), 60)["decision"] == RA.DECISION_UNDECIDED


def test_decide_direct_by_ratio_and_by_diff():
    assert RA.decide(stats(ratio=(0.95, 0.85, 1.05)), 60)["decision"] == RA.DECISION_DIRECT
    assert RA.decide(stats(diff=(-0.3, -0.5, -0.11)), 60)["decision"] == RA.DECISION_DIRECT


def test_decide_conflict_is_undecided():
    d = RA.decide(stats(ratio=(0.80, 0.86, 0.89)), 60)
    assert d["decision"] == RA.DECISION_UNDECIDED and "衝突" in d["reasons"][0]


def test_decide_fail_closed_cases():
    assert RA.decide(stats(), 39)["decision"] == RA.DECISION_UNDECIDED
    assert RA.decide(stats(), 40)["decision"] == RA.DECISION_CONFIRM
    assert RA.decide(stats(), 60, switch_missing=True)["decision"] == RA.DECISION_UNDECIDED
    assert RA.decide(stats(), 60, harness_errors=["missing_assigned_cell"])["decision"] == RA.DECISION_VOID
    s = stats()
    s["wall_ratio"]["ci95"]["upper"] = None
    assert RA.decide(s, 60)["decision"] == RA.DECISION_UNDECIDED


# --------------------------------------------------------------------------- 作廢格與讀檔


def test_void_cells_exclude_group_without_imputation():
    cells = two_group_cells()
    for t in ("m12",):
        for g in ("g1", "g2"):
            for r in (1, 2):
                cells[(t, g, r)] = cell(True, 20)
    cells[("m27", "g2", 2)] = cell(False, 40, infra=True)
    valid, excl = RA.valid_groups(cells, ["g1", "g2"], RA.MODEL_TAGS)
    assert valid == ["g1"] and excl == {"g2": ["m27_r2_infra_void"]}
    valid912, _ = RA.valid_groups(cells, ["g1", "g2"], ("m09", "m12"))
    assert valid912 == ["g1", "g2"]
    summary = RA.model_summary(cells, "m27", valid)
    assert summary["full_correct"] == {"numerator": 2, "denominator": 2, "value": 1.0}


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj) + "\n", encoding="utf-8")


def write_rep(root: Path, set_id: str, rep: int, claims, state: str, *, wall: float, infra: bool = False) -> None:
    d = root / "cells" / set_id / f"r{rep}"
    write_json(d / "c0" / "done.json", {"infra_void": infra, "rc": 0, "wall_s": wall, "model": "synthetic-model",
                                        "usage": {"input": 10, "output": 5}})
    (d / "c0" / "report.md").write_text(render(claims, state), encoding="utf-8")
    rows = [{"type": "message", "timestamp": 1.0, "message": {"role": "user"}},
            {"type": "message", "timestamp": 2.0, "message": {"role": "assistant", "stopReason": "stop"}}]
    (d / "c0" / "run" / "sessions").mkdir(parents=True, exist_ok=True)
    (d / "c0" / "run" / "sessions" / "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    write_json(d / "A" / "cell.json", {"infra_void": infra, "stop_reason": "max_rounds_or_no_repair", "rounds_run": 0})
    write_json(d / "A" / "done.json", {"infra_void": infra})


def build_batch(tmp_path: Path, n: int, *, small_state="blank", large_state="correct"):
    claims = make_claims()
    sets = [f"set_{i:02d}" for i in range(1, n + 1)]
    manifest = {"sets": [{"set": s, "claims": claims} for s in sets]}
    mpath = tmp_path / "manifest.json"
    write_json(mpath, manifest)
    roots = []
    walls = {"m09": 10.0, "m12": 20.0, "m27": 100.0}
    states = {"m09": small_state, "m12": "wrong", "m27": large_state}
    for tag in RA.MODEL_TAGS:
        for host in RA.HOSTS:
            root = tmp_path / f"routebase_{tag}_{host}"
            (root / "cells").mkdir(parents=True)
            roots.append(root)
    for i, s in enumerate(sets, start=1):
        host = "1003" if i % 2 else "1004"
        for tag in RA.MODEL_TAGS:
            for rep in (1, 2):
                st = states[tag] if (tag != "m09" or i % 4 == 0) else "correct"
                write_rep(tmp_path / f"routebase_{tag}_{host}", s, rep, claims, st, wall=walls[tag])
    return mpath, roots, sets


def switch_json(path: Path) -> Path:
    write_json(path, {"switches": [{"host": h, "to_model": m, "unload_s": 1, "load_s": 2, "first_long_request_s": 3}
                                   for h in RA.HOSTS for m in ("m12", "m27")]})
    return path


def test_end_to_end_confirm_branch(tmp_path):
    mpath, roots, _ = build_batch(tmp_path, 40)
    out = tmp_path / "out.json"
    rc = RA.main(["--manifest", str(mpath), "--roots", *map(str, roots),
                  "--switch-timing", str(switch_json(tmp_path / "sw.json")), "--out", str(out)])
    res = json.loads(out.read_text(encoding="utf-8"))
    assert rc == 0 and res["harness_errors"] == []
    assert res["valid_groups_all_models"] == 40
    assert res["decision"]["decision"] == RA.DECISION_CONFIRM, res["conclusion"]
    assert res["per_model"]["m09"]["fdet_reason_counts"]["blank_line"]["numerator"] == 20
    assert "synthetic-model" not in json.dumps(res["per_model"])
    assert res["excluded_groups"]["count"] == 0
    assert res["pairs"]["m09->m27"]["stats"]["escalation_rate_e"] == {"numerator": 20, "denominator": 80, "value": 0.25}


def test_end_to_end_missing_switch_and_small_n(tmp_path):
    mpath, roots, sets = build_batch(tmp_path, 6)
    claims = make_claims()
    _, claims_by_set, _ = RA.FA.load_manifest(mpath)
    scanned = RA.scan_roots(roots, sets, claims_by_set)
    res = RA.analyze(scanned, sets, None)
    assert res["decision"]["decision"] == RA.DECISION_UNDECIDED
    assert "少於 40" in res["conclusion"]
    assert claims


def test_harness_errors_fail_closed(tmp_path):
    mpath, roots, sets = build_batch(tmp_path, 4)
    _, claims_by_set, _ = RA.FA.load_manifest(mpath)
    (roots[0] / "cells" / "set_01" / "r1" / "A" / "cell.json").unlink()
    (roots[0] / "runner.log").write_text("ERROR boom\n", encoding="utf-8")
    bad = tmp_path / "routebase_m99_1003"
    bad.mkdir()
    scanned = RA.scan_roots([*roots, bad], sets, claims_by_set)
    assert "missing_A_cell_json" in scanned["harness_errors"]
    assert "uncaught_harness_exception_in_runner_log" in scanned["harness_errors"]
    assert "root_name_shape_error" in scanned["harness_errors"]
    res = RA.analyze(scanned, sets, None)
    assert res["decision"]["decision"] == RA.DECISION_VOID and res["per_model"] == {}


def test_group_split_across_hosts_is_harness_error(tmp_path):
    mpath, roots, sets = build_batch(tmp_path, 2)
    _, claims_by_set, _ = RA.FA.load_manifest(mpath)
    src = tmp_path / "routebase_m27_1003" / "cells" / "set_01"
    dst = tmp_path / "routebase_m27_1004" / "cells" / "set_01"
    src.rename(dst)
    scanned = RA.scan_roots(roots, sets, claims_by_set)
    assert "group_split_across_hosts" in scanned["harness_errors"]


def test_infra_void_cell_on_disk_is_excluded_not_zero(tmp_path):
    mpath, roots, sets = build_batch(tmp_path, 4)
    claims = make_claims()
    write_rep(tmp_path / "routebase_m12_1003", "set_01", 1, claims, "wrong", wall=0.0, infra=True)
    _, claims_by_set, _ = RA.FA.load_manifest(mpath)
    scanned = RA.scan_roots(roots, sets, claims_by_set)
    assert scanned["harness_errors"] == []
    res = RA.analyze(scanned, sets, RA.load_switch_timing(json.loads(switch_json(tmp_path / "s.json").read_text())))
    assert res["excluded_groups"]["reasons"] == {"set_01": ["m12_r1_infra_void"]}
    assert res["pairs"]["m09->m27"]["groups"] == 4  # m12 void does not touch the primary pair
    assert res["per_model"]["m27"]["drafts"] == 6


def test_switch_timing_fail_closed():
    assert RA.load_switch_timing({"switches": [{"host": "1003", "to_model": "m27", "unload_s": 1, "load_s": None,
                                                "first_long_request_s": 1}]}) == {}
    with pytest.raises(ValueError):
        RA.load_switch_timing({"switches": [{"host": "1003", "to_model": "m27", "unload_s": 1, "load_s": "x",
                                             "first_long_request_s": 1}]})
    with pytest.raises(ValueError):
        RA.load_switch_timing({"switches": [{"host": "1003", "to_model": "m27", "unload_s": -1, "load_s": None,
                                             "first_long_request_s": 1}]})
    with pytest.raises(ValueError, match="duplicate"):
        RA.load_switch_timing({"switches": [
            {"host": "1003", "to_model": "m27", "unload_s": 1, "load_s": None, "first_long_request_s": 1},
            {"host": "1003", "to_model": "m27", "unload_s": 1, "load_s": 1, "first_long_request_s": 1}]})
    with pytest.raises(ValueError):
        RA.load_switch_timing({"switches": [{"host": "9999", "to_model": "m27", "unload_s": 1, "load_s": 1,
                                             "first_long_request_s": 1}]})
    ok = RA.load_switch_timing({"switches": [{"host": "1003", "to_model": "m27", "unload_s": 1, "load_s": 2,
                                              "first_long_request_s": 3}]})
    assert ok == {("1003", "m27"): 6.0}
