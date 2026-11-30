"""Synthetic tests for the post-hoc formal review-load description.

All reports, values, entities, and flags here are artificial fixtures.  These
tests never read the private experiment-data root and never invoke a model.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO / "ops" / "redo" / "audit" / "repair_formal_20261129" / "posthoc_review_load" / "review_load.py"
spec = importlib.util.spec_from_file_location("posthoc_review_load", MODULE_PATH)
assert spec is not None and spec.loader is not None
RL = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = RL
spec.loader.exec_module(RL)


def row(cid: str, filled: bool, verdict: str | None, is_flagged: bool) -> dict:
    return {
        "set": "set_T",
        "rep": 1,
        "claim_id": cid,
        "filled": filled,
        "verdict": verdict,
        "m1_flag": is_flagged,
    }


def test_line_level_ratios_and_blank_split_on_synthetic_rows():
    rows = [
        row("c01", True, "correct", False),
        row("c02", True, "wrong", True),
        row("c03", True, "wrong", False),
        row("c04", True, "correct", True),
        row("c05", True, "wrong_incomplete", True),
        row("c06", True, "parse_error", True),
        row("c07", False, None, True),
    ]
    out = RL.summarize_line_level(rows)
    assert out["rows_total"] == 7
    assert out["adjudicable_rows"] == 5
    assert out["wrong_rows"] == 3
    assert out["review_ratio"] == {"num": 3, "den": 5, "rate": 3 / 5}
    assert out["covered_wrong_ratio"] == {"num": 2, "den": 3, "rate": 2 / 3}
    assert out["unflagged_wrong_ratio"] == {"num": 1, "den": 2, "rate": 1 / 2}
    split = out["blank_split"]
    assert split["blank_rows_total"] == 1
    assert split["blank_rows_flagged"] == 1
    assert split["blank_rows_unflagged"] == 0
    assert split["blank_caused"]["review_rows"] == 1
    assert split["blank_caused"]["covered_wrong_rows"] == 0
    assert split["filled_suspicious_caused"]["review_rows"] == 4
    assert split["filled_suspicious_caused"]["covered_wrong_rows"] == 2
    assert split["filled_suspicious_caused"]["parse_error_rows"] == 1


def test_document_four_cells_ratios_and_blank_classes():
    rows = []
    for set_id, rep, flags, filled_flags in [
        ("set_A", 1, [], []),
        ("set_B", 1, [], []),
        ("set_C", 1, ["c01"], ["c01"]),
        ("set_D", 1, ["c01", "c02"], ["c01"]),
    ]:
        for cid in ("c01", "c02"):
            is_flagged = cid in flags
            filled = cid in filled_flags or not is_flagged
            rows.append({
                "set": set_id,
                "rep": rep,
                "claim_id": cid,
                "filled": filled,
                "verdict": "correct" if filled else None,
                "m1_flag": is_flagged,
            })
    full = {("set_A", 1): True, ("set_B", 1): False, ("set_C", 1): True, ("set_D", 1): False}
    out, details = RL.summarize_documents(rows, full)
    assert out["four_cells"] == {
        "no_flag": {"full_correct": 1, "with_error": 1, "total": 2},
        "flagged": {"full_correct": 1, "with_error": 1, "total": 2},
    }
    assert out["reviewed_documents_ratio"] == {"num": 2, "den": 4, "rate": 0.5}
    assert out["missed_error_documents"] == 1
    assert out["error_documents_total"] == 2
    assert out["missed_error_share_of_error_documents"] == {"num": 1, "den": 2, "rate": 0.5}
    assert out["flagged_blank_classification"] == {
        "blank_only": 0,
        "filled_suspicious_only": 1,
        "both": 1,
        "any_filled_suspicious": 2,
    }
    assert len(details) == 4


def make_claims() -> list[dict]:
    return [
        {
            "id": f"c{i:02d}",
            "label": f"Synthetic row {i} apps (goals)",
            "template_line": f"- Synthetic row {i} apps (goals):",
            "answer": {"kind": "integer_pair", "components": {"apps": 20 + i, "goals": i}, "display": f"{20 + i} ({i})"},
        }
        for i in range(1, 5)
    ]


def value_for(claim: dict, state: str) -> str | None:
    comp = claim["answer"]["components"]
    if state == "correct":
        return f"{comp['apps']} ({comp['goals']})"
    if state == "wrong":
        return f"{comp['apps'] + 1} ({comp['goals']})"
    if state == "blank":
        return "____"
    raise ValueError(state)


def render_report(claims: list[dict], states: dict[str, str]) -> str:
    lines = ["# synthetic"]
    for claim in claims:
        lines.append(f"{claim['template_line'].rstrip()} {value_for(claim, states[claim['id']])}")
    return "\n".join(lines) + "\n"


def write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def write_rep(
    root: Path,
    set_id: str,
    rep: int,
    claims: list[dict],
    *,
    c0_states: dict[str, str],
    l_states: dict[str, str],
    initial_flags: list[str],
    final_flags: list[str],
    f1_ids: set[str],
) -> None:
    rep_dir = root / "cells" / set_id / f"r{rep}"
    c0 = rep_dir / "c0"
    c0.mkdir(parents=True, exist_ok=True)
    (c0 / "report.md").write_text(render_report(claims, c0_states), encoding="utf-8")
    write_json(c0 / "done.json", {"infra_void": False})
    write_json(c0 / "flags.json", {
        "flags_by_claim": {
            claim["id"]: {"F1": claim["id"] in f1_ids, "is_blank": c0_states[claim["id"]] == "blank"}
            for claim in claims
        },
        "flagged_ids": initial_flags,
    })
    fa, _hashes, _repo = RL.load_formal_analysis()
    for arm, dirname in fa.ARMS.items():
        adir = rep_dir / dirname
        adir.mkdir(parents=True, exist_ok=True)
        states = l_states if arm == "L" else {claim["id"]: "correct" for claim in claims}
        (adir / "report.md").write_text(render_report(claims, states), encoding="utf-8")
        write_json(adir / "cell.json", {
            "set": set_id,
            "rep": rep,
            "arm": arm,
            "infra_void": False,
            "used_tokens_total": 10,
            "rounds": [],
            "rounds_run": 0,
            "row_lock_enabled": arm in {"L", "R"},
            "unauthorized_edit_rounds": [] if arm in {"L", "R"} else None,
            "unauthorized_edits_total": 0 if arm in {"L", "R"} else None,
            "snippets_located_count": 0 if arm == "F" else None,
            "c0_flagged_ids": initial_flags if arm == "L" else [],
            "final_flagged_ids": final_flags if arm == "L" else [],
        })
        write_json(adir / "done.json", {"infra_void": False, "rounds_run": 0})


def build_end_to_end(tmp_path: Path):
    claims = make_claims()
    roots = []
    for host in ("1003", "1004"):
        root = tmp_path / f"repairformal_w01_q9_{host}"
        root.mkdir(parents=True)
        (root / "runner.log").write_text("batch end; errors=[]\n", encoding="utf-8")
        roots.append(root)
    correct = {c["id"]: "correct" for c in claims}
    wrong_c2 = correct | {"c02": "wrong"}
    wrong_c2_blank_c3 = wrong_c2 | {"c03": "blank"}
    scenarios = [
        ("set_01", 1, roots[0], correct, correct, [], [], set()),
        ("set_01", 2, roots[0], wrong_c2, wrong_c2, [], [], set()),
        ("set_02", 1, roots[1], correct, correct, ["c01"], ["c01"], {"c01"}),
        ("set_02", 2, roots[1], wrong_c2_blank_c3, wrong_c2_blank_c3, ["c01", "c03"], ["c01"], {"c01"}),
    ]
    for set_id, rep, root, c0_states, l_states, initial, final, f1 in scenarios:
        write_rep(root, set_id, rep, claims, c0_states=c0_states, l_states=l_states, initial_flags=initial, final_flags=final, f1_ids=f1)
    manifest = {"sets": [{"set": "set_01", "claims": claims}, {"set": "set_02", "claims": claims}]}
    manifest_path = tmp_path / "manifest.json"
    write_json(manifest_path, manifest)
    return roots, manifest_path


def make_matching_frozen(tmp_path: Path, roots: list[Path], manifest_path: Path) -> Path:
    fa, _hashes, _repo = RL.load_formal_analysis()
    set_order, claims_by_set, _manifest = fa.load_manifest(manifest_path)
    scanned, _mode = RL.scan_inputs(fa, roots, set_order, claims_by_set)
    fa.score_cells(scanned["cells"], claims_by_set, RL.PRIMARY_SCORER)
    det_rows, _integrity = fa.detector_rows(scanned["cells"], claims_by_set, RL.PRIMARY_SCORER)
    aggregate = fa.detector_aggregate(det_rows)
    frozen = {"scorer_analyses": {RL.PRIMARY_SCORER: {"detector_gate_first": {"overall": aggregate["overall"]}}}}
    path = tmp_path / "frozen.json"
    write_json(path, frozen)
    return path


def test_end_to_end_four_cells_and_l_field_on_synthetic_cells(tmp_path):
    roots, manifest_path = build_end_to_end(tmp_path)
    frozen = make_matching_frozen(tmp_path, roots, manifest_path)
    result, private = RL.analyze_review_load(roots, manifest_path, frozen)

    c0_four = result["c0"]["document_level"]["four_cells"]
    assert c0_four == {
        "no_flag": {"full_correct": 1, "with_error": 1, "total": 2},
        "flagged": {"full_correct": 1, "with_error": 1, "total": 2},
    }
    assert result["c0"]["document_level"]["reviewed_documents_ratio"] == {"num": 2, "den": 4, "rate": 0.5}
    assert result["c0"]["document_level"]["missed_error_documents"] == 1
    assert result["c0"]["document_level"]["missed_error_share_of_error_documents"]["rate"] == 0.5
    assert result["c0"]["document_level"]["flagged_blank_classification"] == {
        "blank_only": 0,
        "filled_suspicious_only": 1,
        "both": 1,
        "any_filled_suspicious": 2,
    }
    assert result["l_final"]["status"] == "computed"
    assert result["l_final"]["field_coverage"]["cells_with_valid_field"] == 4
    assert result["l_final"]["line_level"]["rows_total"] == 16
    assert len(private["row_detail_c0.jsonl"]) == 16
    assert len(private["document_detail_c0.jsonl"]) == 4


def test_partial_l_field_coverage_is_reported(tmp_path):
    roots, manifest_path = build_end_to_end(tmp_path)
    target = roots[0] / "cells" / "set_01" / "r1" / "L" / "cell.json"
    obj = json.loads(target.read_text(encoding="utf-8"))
    del obj["final_flagged_ids"]
    target.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    frozen = make_matching_frozen(tmp_path, roots, manifest_path)
    result, _private = RL.analyze_review_load(roots, manifest_path, frozen)
    coverage = result["l_final"]["field_coverage"]
    assert result["l_final"]["status"] == "computed_partial_coverage"
    assert coverage["cells_with_valid_field"] == 3
    assert coverage["cells_missing_or_invalid_field"] == 1
    assert coverage["coverage_ratio"] == {"num": 3, "den": 4, "rate": 0.75}
