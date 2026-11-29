"""Synthetic unit tests for the frozen formal-batch analysis program.

All fixture values are synthetic toy integers.  The tests never read or write the
private experiment-data root and never invoke a model.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.analysis import formal_analysis as FA  # noqa: E402


def make_claims(n: int = 1) -> list[dict]:
    claims = []
    for i in range(1, n + 1):
        claims.append({
            "id": f"c{i:02d}",
            "label": f"Synthetic row {i} apps (goals)",
            "template_line": f"- Synthetic row {i} apps (goals):",
            "answer": {
                "kind": "integer_pair",
                "components": {"apps": 20 + i, "goals": i},
                "display": f"{20 + i} ({i})",
            },
        })
    return claims


def correct_value(claim: dict) -> str:
    comp = claim["answer"]["components"]
    return f"{comp['apps']} ({comp['goals']})"


def wrong_value(claim: dict) -> str:
    comp = claim["answer"]["components"]
    return f"{comp['apps'] + 1} ({comp['goals']})"


def incomplete_value(claim: dict) -> str:
    return str(claim["answer"]["components"]["apps"])


def render_report(claims: list[dict], states: dict[str, str] | str) -> str:
    lines = ["# synthetic report", ""]
    for claim in claims:
        cid = claim["id"]
        state = states.get(cid, "wrong") if isinstance(states, dict) else states
        if state == "missing":
            continue
        prefix = claim["template_line"].rstrip()
        if state == "correct":
            value = correct_value(claim)
        elif state == "wrong":
            value = wrong_value(claim)
        elif state == "incomplete":
            value = incomplete_value(claim)
        elif state == "parse_error":
            value = "not a synthetic number pair"
        elif state == "blank":
            value = "____"
        else:
            raise ValueError(state)
        lines.append(f"{prefix} {value}")
    return "\n".join(lines) + "\n"


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def source_host(set_id: str, rep: int) -> str:
    return f"{set_id.replace('_', '-')}-r{rep}.d2-sources.example"


def write_c0_session(c0_dir: Path, set_id: str, rep: int, tokens: int = 20) -> None:
    host = source_host(set_id, rep)
    rows = [
        {"message": {"role": "assistant", "usage": {"input": tokens // 2, "output": tokens // 2}, "content": [
            {"type": "toolCall", "name": "bash", "arguments": {"command": f"curl http://{host}/index.html"}}
        ]}},
    ]
    sess = c0_dir / "run" / "sessions"
    sess.mkdir(parents=True, exist_ok=True)
    (sess / "session.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def write_rep(
    root: Path,
    set_id: str,
    rep: int,
    claims: list[dict],
    *,
    arm_states: dict[str, dict[str, str] | str] | None = None,
    c0_states: dict[str, str] | str = "wrong",
    c0_infra: bool = False,
    infra_arms: set[str] | None = None,
    missing_report_arms: set[str] | None = None,
    f_tokens: int = 50,
    l_tokens: int = 100,
    flagged_ids: list[str] | None = None,
    f1_ids: set[str] | None = None,
) -> Path:
    infra_arms = infra_arms or set()
    missing_report_arms = missing_report_arms or set()
    flagged_ids = flagged_ids or []
    f1_ids = f1_ids or set()
    rep_dir = root / "cells" / set_id / f"r{rep}"
    c0 = rep_dir / "c0"
    c0.mkdir(parents=True, exist_ok=True)
    (c0 / "report.md").write_text(render_report(claims, c0_states), encoding="utf-8")
    write_json(c0 / "done.json", {"infra_void": c0_infra, "usage": {"input": 10, "output": 10}, "chain_len": 1})
    flags_by_claim = {}
    for claim in claims:
        cid = claim["id"]
        flags_by_claim[cid] = {"F1": cid in f1_ids, "is_blank": False, "flagged": cid in flagged_ids, "reasons": []}
    write_json(c0 / "flags.json", {
        "flags_by_claim": flags_by_claim,
        "flagged_ids": flagged_ids,
        "flagged_count": len(flagged_ids),
        "fetched_urls": [],
    })
    write_c0_session(c0, set_id, rep)

    arm_states = arm_states or {}
    for arm, dirname in FA.ARMS.items():
        adir = rep_dir / dirname
        adir.mkdir(parents=True, exist_ok=True)
        infra = c0_infra or arm in infra_arms
        state = arm_states.get(arm, "wrong")
        if arm not in missing_report_arms:
            (adir / "report.md").write_text(render_report(claims, state), encoding="utf-8")
        tokens = {"F": f_tokens, "L": l_tokens}.get(arm, 80)
        write_json(adir / "cell.json", {
            "set": set_id,
            "rep": rep,
            "arm": arm,
            "infra_void": infra,
            "used_tokens_total": tokens,
            "rounds": [],
            "rounds_run": 0,
            "row_lock_enabled": arm in {"L", "R"},
            "unauthorized_edit_rounds": [] if arm in {"L", "R"} else None,
            "unauthorized_edits_total": 0 if arm in {"L", "R"} else None,
            "snippets_located_count": 2 if arm == "F" else None,
            "c0_flagged_ids": flagged_ids if arm == "L" else [],
        })
        write_json(adir / "done.json", {"infra_void": infra, "rounds_run": 0})
    return rep_dir


def build_dataset(
    tmp_path: Path,
    n_groups: int,
    *,
    claims: list[dict] | None = None,
    arm_states: dict[str, dict[str, str] | str] | None = None,
    c0_states: dict[str, str] | str = "wrong",
    flagged_ids: list[str] | None = None,
    f1_ids: set[str] | None = None,
) -> tuple[list[Path], Path, dict[str, Path]]:
    claims = claims or make_claims(1)
    manifest = {"schema": "synthetic", "sets": []}
    roots = {}
    for host in ("1003", "1004"):
        root = tmp_path / f"repairformal_w01_q9_{host}"
        root.mkdir(parents=True, exist_ok=True)
        (root / "runner.log").write_text("batch end; errors=[]; stopped=False\n", encoding="utf-8")
        roots[host] = root
    for i in range(1, n_groups + 1):
        set_id = f"set_{i:02d}"
        manifest["sets"].append({"set": set_id, "claims": claims})
        host = "1003" if i % 2 else "1004"
        for rep in (1, 2):
            write_rep(
                roots[host], set_id, rep, claims,
                arm_states=arm_states,
                c0_states=c0_states,
                flagged_ids=flagged_ids,
                f1_ids=f1_ids,
            )
    manifest_path = tmp_path / "manifest.json"
    write_json(manifest_path, manifest)
    return list(roots.values()), manifest_path, roots


def default_winning_states() -> dict[str, str]:
    return {"A": "wrong", "S": "wrong", "L": "correct", "R": "wrong", "F": "correct"}


def analyze(tmp_path: Path, n_groups: int = 4, **kwargs):
    roots, manifest, _ = build_dataset(tmp_path, n_groups, **kwargs)
    return FA.analyze_formal(roots, manifest)


def test_end_to_end_pass_sentence_and_parallel_scorer(tmp_path):
    result = analyze(tmp_path, 8, arm_states=default_winning_states())
    assert result["batch_invalid"] is False
    assert result["fixed_main_sentence_category"] == "pass"
    assert "L 有效" in result["fixed_main_sentence"]
    assert "在此方法與信心水準下，區間上界為" in result["fixed_main_sentence"]
    assert result["independent_replication_authorized"] is False
    primary = result["scorer_analyses"]["v2.1"]
    assert primary["main_comparisons"]["L-S"]["point_estimate"] == 2.0
    assert primary["main_comparisons"]["L-S"]["n_groups"] == 8
    assert primary["main_comparisons"]["L-S"]["holm_adjusted_p"] < 0.05
    assert result["scorer_analyses"]["v2"]["main_comparisons"]["L-S"]["point_estimate"] == 2.0
    first_cell = primary["cell_scoring_summary"][0]
    assert first_cell["arms"]["L"]["full_correct"] is True
    assert first_cell["arms"]["S"]["full_correct"] is False
    assert set(first_cell["arms"]) == {"A", "S", "L", "R", "F"}


def test_end_to_end_significant_reverse(tmp_path):
    states = {"A": "wrong", "S": "correct", "L": "wrong", "R": "wrong", "F": "wrong"}
    result = analyze(tmp_path, 8, arm_states=states)
    assert result["batch_invalid"] is False
    assert result["fixed_main_sentence_category"] == "significant_reverse"
    assert "L 顯著低於 S" in result["fixed_main_sentence"]


def test_fixed_five_category_classification_and_verbatim_parts():
    assert FA.classify_main_sentence(0.3, 0.01) == "pass"
    assert FA.classify_main_sentence(-0.3, 0.01) == "significant_reverse"
    assert FA.classify_main_sentence(0.1, 0.01) == "significant_positive_below_threshold"
    assert FA.classify_main_sentence(0.3, 0.20) == "positive_undecided"
    assert FA.classify_main_sentence(-0.1, 0.20) == "near_zero_undecided"

    common = dict(n=80, point=0.3, lower=-0.1, upper=0.7, holm_p=0.2, void_high=False)
    assert "L 有效" in FA.fixed_sentence("pass", **common)
    assert "方向為反" in FA.fixed_sentence("significant_reverse", **common)
    assert "未達事前最小有意義量 +0.2" in FA.fixed_sentence("significant_positive_below_threshold", **common)
    positive = FA.fixed_sentence("positive_undecided", **common)
    assert "效果點估計為正" in positive
    assert FA.REPLICATION_SENTENCE in positive
    near_zero = FA.fixed_sentence("near_zero_undecided", **common)
    assert "這不是效果為零或兩臂一樣的證明" in near_zero
    high_void = FA.fixed_sentence("positive_undecided", **(common | {"void_high": True}))
    assert high_void.endswith(FA.VOID_HIGH_SENTENCE)
    for template in FA.FIXED_SENTENCE_PARTS.values():
        assert "在此方法與信心水準下，區間上界為" in template


def test_c0_infra_void_excludes_group_from_all_main_comparisons(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 4, arm_states=default_winning_states())
    done = rootmap["1003"] / "cells" / "set_01" / "r1" / "c0" / "done.json"
    obj = json.loads(done.read_text())
    obj["infra_void"] = True
    done.write_text(json.dumps(obj), encoding="utf-8")
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is False
    primary = result["scorer_analyses"]["v2.1"]
    for comp in ("L-S", "L-R"):
        assert primary["main_comparisons"][comp]["n_groups"] == 3
        assert primary["main_comparisons"][comp]["excluded_groups"] == 1
    assert result["denominator_table"]["c0_infra_void_cells"] == 1


def test_single_arm_infra_void_excludes_only_comparisons_involving_that_arm(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 4, arm_states=default_winning_states())
    for filename in ("cell.json", "done.json"):
        path = rootmap["1003"] / "cells" / "set_01" / "r1" / "TB" / filename
        obj = json.loads(path.read_text())
        obj["infra_void"] = True
        path.write_text(json.dumps(obj), encoding="utf-8")
    result = FA.analyze_formal(roots, manifest)
    primary = result["scorer_analyses"]["v2.1"]
    assert primary["main_comparisons"]["L-S"]["n_groups"] == 3
    assert primary["main_comparisons"]["L-R"]["n_groups"] == 4
    assert result["denominator_table"]["single_arm_infra_void_cells_excluding_c0_cause"]["S"] == 1
    sens = primary["sensitivity_analyses"]
    assert sens["void_as_zero"]["L-S"]["n_groups"] == 4
    assert sens["nonvoid_fraction"]["L-S"]["n_groups"] == 4


def test_noninfra_missing_report_is_scored_not_excluded(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 4, arm_states=default_winning_states())
    report = rootmap["1003"] / "cells" / "set_01" / "r1" / "TB" / "report.md"
    report.unlink()
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is False
    primary = result["scorer_analyses"]["v2.1"]
    assert primary["main_comparisons"]["L-S"]["n_groups"] == 4
    assert result["denominator_table"]["noninfra_missing_report_cells"]["S"] == 1
    row = next(r for r in primary["cell_scoring_summary"] if r["set"] == "set_01" and r["rep"] == 1)
    assert row["arms"]["S"]["report_present"] is False
    assert row["arms"]["S"]["full_correct"] is False


def test_uncaught_harness_error_marks_whole_batch_invalid(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 2, arm_states=default_winning_states())
    log = rootmap["1003"] / "runner.log"
    log.write_text(log.read_text() + "set_01 r1 ERROR synthetic uncaught\n", encoding="utf-8")
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is True
    assert result["harness_error_counts"]["uncaught_harness_exception_in_runner_log"] == 1
    assert result["fixed_main_sentence"] is None


def test_missing_harness_artifact_marks_whole_batch_invalid(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 2, arm_states=default_winning_states())
    (rootmap["1003"] / "cells" / "set_01" / "r1" / "L" / "cell.json").unlink()
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is True
    assert result["harness_error_counts"]["missing_L_cell_json"] == 1


def test_missing_row_lock_or_snippet_fields_fail_closed(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 2, arm_states=default_winning_states())
    lcell = rootmap["1003"] / "cells" / "set_01" / "r1" / "L" / "cell.json"
    obj = json.loads(lcell.read_text())
    obj.pop("row_lock_enabled", None)
    lcell.write_text(json.dumps(obj), encoding="utf-8")
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is True
    assert result["harness_error_counts"]["missing_or_invalid_L_row_lock_enabled"] >= 1

    roots2, manifest2, rootmap2 = build_dataset(tmp_path / "second", 2, arm_states=default_winning_states())
    fcell = rootmap2["1003"] / "cells" / "set_01" / "r1" / "F" / "cell.json"
    fobj = json.loads(fcell.read_text())
    fobj.pop("snippets_located_count", None)
    fcell.write_text(json.dumps(fobj), encoding="utf-8")
    result2 = FA.analyze_formal(roots2, manifest2)
    assert result2["batch_invalid"] is True
    assert result2["harness_error_counts"]["missing_or_invalid_F_snippets_located_count"] >= 1


def test_missing_or_inconsistent_flag_artifacts_fail_closed(tmp_path):
    roots, manifest, rootmap = build_dataset(tmp_path, 2, arm_states=default_winning_states())
    lcell = rootmap["1003"] / "cells" / "set_01" / "r1" / "L" / "cell.json"
    obj = json.loads(lcell.read_text())
    obj.pop("c0_flagged_ids", None)
    lcell.write_text(json.dumps(obj), encoding="utf-8")
    result = FA.analyze_formal(roots, manifest)
    assert result["batch_invalid"] is True
    assert result["harness_error_counts"]["missing_flag_artifact"] >= 1

    roots2, manifest2, rootmap2 = build_dataset(tmp_path / "second", 2, arm_states=default_winning_states())
    lcell2 = rootmap2["1003"] / "cells" / "set_01" / "r1" / "L" / "cell.json"
    fobj = json.loads(lcell2.read_text())
    fobj["c0_flagged_ids"] = ["c1"]
    lcell2.write_text(json.dumps(fobj), encoding="utf-8")
    result2 = FA.analyze_formal(roots2, manifest2)
    assert result2["batch_invalid"] is True
    assert result2["harness_error_counts"]["detector_integrity_mismatch"] >= 1


def test_detector_gate_table_overlap_and_exact_threshold(tmp_path):
    claims = make_claims(6)
    c0_states = {
        "c01": "wrong",
        "c02": "wrong",
        "c03": "wrong",
        "c04": "incomplete",
        "c05": "correct",
        "c06": "correct",
    }
    # Four wrong rows per cell are flagged through D3; one correct row per cell
    # is also flagged through D3.  Over 8 cells this gives 32/32 wrong flagged
    # and 8/16 correct flagged, exactly the frozen 2x threshold.
    flagged = ["c01", "c02", "c03", "c04", "c06"]
    result = analyze(
        tmp_path,
        4,
        claims=claims,
        c0_states=c0_states,
        arm_states=default_winning_states(),
        flagged_ids=flagged,
        f1_ids={"c01", "c02", "c03", "c04", "c06"},
    )
    assert result["batch_invalid"] is False
    det = result["scorer_analyses"]["v2.1"]["detector_gate_first"]
    assert det["overall"]["wrong_rows"] == 32
    assert det["overall"]["wrong_rows_flagged"] == {"num": 32, "den": 32, "rate": 1.0}
    assert det["overall"]["correct_rows_flagged"] == {"num": 8, "den": 16, "rate": 0.5}
    assert det["gate"]["passed"] is True
    assert det["overall"]["d_overlap_counts_filled_rows"]["D2+D3"] == 8
    assert det["overall"]["by_flag_class"]["D3"]["rows"] == 40
    assert det["input_spec"]["join_key"] == "(set, rep, claim_id)"


def test_e3_flag_internal_rate_counts_blank_rows_as_noncorrect(tmp_path):
    claims = make_claims(2)
    result = analyze(
        tmp_path,
        2,
        claims=claims,
        c0_states={"c01": "blank", "c02": "correct"},
        arm_states=default_winning_states(),
        flagged_ids=["c01"],
    )
    assert result["batch_invalid"] is False
    det = result["scorer_analyses"]["v2.1"]["detector_gate_first"]
    d1 = det["overall"]["by_flag_class"]["D1"]
    assert d1["flagged_rows_in_e3_denominator"] == 4
    assert d1["noncorrect_rows_among_flagged"] == 4
    assert d1["flag_internal_wrong_rate"] == 1.0
    assert det["overall"]["blank_rows_excluded"] == 4


def test_repair_split_e_rules_and_e5_second_revision(tmp_path):
    claims = make_claims(3)
    c0_states = {"c01": "wrong", "c02": "incomplete", "c03": "parse_error"}
    states = {"A": "wrong", "S": "wrong", "L": "correct", "R": "wrong", "F": "correct"}
    result = analyze(
        tmp_path,
        3,
        claims=claims,
        c0_states=c0_states,
        arm_states=states,
        flagged_ids=["c02", "c03"],
    )
    assert result["batch_invalid"] is False
    primary = result["scorer_analyses"]["v2.1"]
    trans = primary["transitions"]["L"]
    assert trans["strict_wrong_to_correct"]["num"] == 6
    assert trans["format_completion_to_correct"]["num"] == 12
    assert trans["strict_wrong_to_correct"]["num"] != trans["format_completion_to_correct"]["num"]
    assert primary["e_rules"]["E1"]["triggered"] is False
    assert primary["e_rules"]["E2"]["triggered"] is False
    assert primary["e_rules"]["E4"]["triggered"] is False
    e5 = primary["e_rules"]["E5"]
    assert e5["revision"].startswith("E5 second revision")
    assert e5["accuracy_leg"]["holds"] is True
    assert e5["cost_leg"]["evaluable"] is True
    assert e5["cost_leg"]["upper_at_most_1"] is True
    assert e5["both_legs_hold"] is True
    assert "在已有一份找過頁的初稿的前提下" in e5["conclusion_sentence_if_both_hold"]


def test_leave_two_tie_rule_and_holm_are_deterministic():
    rows = [
        {"set": "set_02", "diff": 1.0},
        {"set": "set_01", "diff": 1.0},
        {"set": "set_03", "diff": 0.0},
        {"set": "set_04", "diff": -1.0},
    ]
    one = FA.leave_top_two_sensitivity(rows, "L-S")
    two = FA.leave_top_two_sensitivity(rows, "L-S")
    assert one == two
    assert one["removed_count"] == 2
    assert "sha256(comparison|set_id|formal-sensitivity-tie)" in one["tie_rule"]
    assert FA.holm_adjusted({"L-S": 0.02, "L-R": 0.03}) == {"L-S": 0.04, "L-R": 0.04}
