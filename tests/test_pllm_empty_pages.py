"""Synthetic empty-page-pool tests for P-LLM."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

from pllm_common import GroupRef, fetched_pages, source_host  # noqa: E402
from pllm_generate import build_prompt, generate_group  # noqa: E402
from pllm_run import execute_sandbox_stage, rebuild_stage, selection_stage  # noqa: E402


def claims() -> list[dict]:
    return [
        {"id": "c01", "label": "row one", "template_line": "- row one: ", "structure_type": "table"},
        {"id": "c02", "label": "row two", "template_line": "- row two: ", "structure_type": "table"},
    ]


def make_group(tmp_path: Path, set_id: str = "set_91", pages: tuple[tuple[str, ...], tuple[str, ...]] = ((), ())) -> GroupRef:
    root = tmp_path / f"{set_id}_root"
    access_rows = []
    for rep in (1, 2):
        cell = root / "cells" / set_id / f"r{rep}"
        frozen = cell / "c0" / "site_frozen"
        frozen.mkdir(parents=True, exist_ok=True)
        (cell / "c0" / "report.md").write_text("- row one: 1 (0)\n- row two: wrong\n", encoding="utf-8")
        (cell / "L").mkdir(parents=True, exist_ok=True)
        (cell / "L" / "cell.json").write_text(json.dumps({"c0_flagged_ids": ["c02"]}), encoding="utf-8")
        for name in pages[rep - 1]:
            (frozen / name).write_text("<html><table><tr><td>alpha</td></tr></table></html>", encoding="utf-8")
            host = source_host(set_id, rep)
            access_rows.append({"arm": "c0", "cycle": 0, "status": 200, "host": host, "path": f"https://{host}/{name}"})
    root.mkdir(parents=True, exist_ok=True)
    (root / "access.jsonl").write_text("".join(json.dumps(r) + "\n" for r in access_rows), encoding="utf-8")
    return GroupRef(set_id=set_id, host="1003", wave=1, root_name="root", root_path=root)


def spec_for(group: GroupRef) -> SimpleNamespace:
    return SimpleNamespace(
        name="dev",
        groups=(group,),
        set_order=(group.set_id,),
        public_claims_by_set={group.set_id: tuple(claims())},
    )


def test_empty_pool_is_data_not_exception_and_prompt_uses_only_nonempty_rep(tmp_path) -> None:
    group = make_group(tmp_path, pages=(("p1.html",), ()))
    assert fetched_pages(group, 2) == []
    prompt, meta = build_prompt(spec_for(group), group, "v1")
    assert meta["page_reps_used"] == [1]
    assert meta["empty_page_pool_reps"] == [2]
    assert meta["deduplicated_page_count"] == 1
    assert "alpha" in prompt


def test_both_reps_empty_generates_no_candidates_and_is_not_infra_void(tmp_path) -> None:
    group = make_group(tmp_path)
    run_dir = tmp_path / "run"
    got = generate_group(spec_for(group), group, {}, run_dir, 2, 0.7, "v1")
    assert got["no_fetched_pages"] is True
    assert got["infra_void"] is False
    assert got["candidates"] == []
    assert not (run_dir / "groups" / group.set_id / "prompt.txt").is_file()


def test_one_empty_rep_is_excluded_from_selection_denominator_and_keeps_c0(tmp_path) -> None:
    group = make_group(tmp_path, pages=(("p1.html",), ()))
    spec = spec_for(group)
    run_dir = tmp_path / "run"
    gdir = run_dir / "groups" / group.set_id
    gdir.mkdir(parents=True)
    (gdir / "generation_summary.json").write_text(json.dumps({
        "candidates": [{"candidate_index": 1, "transport_failure": False, "source_extracted": True}]
    }), encoding="utf-8")
    out = gdir / "sandbox" / "r1"
    out.mkdir(parents=True)
    (out / "candidate_01.result.json").write_text(json.dumps({
        "ok": True,
        "merged": {"row one": "1 (0)", "row two": "2 (1)"},
    }), encoding="utf-8")

    selection_stage(spec, run_dir, [group.set_id], 1.0)
    selection = json.loads((gdir / "selection.json").read_text(encoding="utf-8"))
    assert selection["adopted"] is True
    assert selection["denominator"] == 1
    assert selection["best_rate"] == 1.0

    before_r2 = (Path(group.root_path) / "cells" / group.set_id / "r2" / "c0" / "report.md").read_text(encoding="utf-8")
    rebuild_stage(spec, run_dir, [group.set_id])
    r1 = (gdir / "rebuilt" / "r1" / "report.md").read_text(encoding="utf-8")
    r2 = (gdir / "rebuilt" / "r2" / "report.md").read_text(encoding="utf-8")
    assert "- row two: 2 (1)\n" in r1
    assert r2 == before_r2
    inp = json.loads((gdir / "rebuilt" / "r2" / "rebuild_input_private.json").read_text(encoding="utf-8"))
    assert inp["application_skipped_reason"] == "no_fetched_pages"


def test_both_reps_empty_selects_no_fetched_pages_without_infra_void(tmp_path) -> None:
    group = make_group(tmp_path)
    spec = spec_for(group)
    run_dir = tmp_path / "run"
    generate_group(spec, group, {}, run_dir, 2, 0.7, "v1")
    selection_stage(spec, run_dir, [group.set_id], 0.8)
    selection = json.loads((run_dir / "groups" / group.set_id / "selection.json").read_text(encoding="utf-8"))
    assert selection["adopted"] is False
    assert selection["reason"] == "no_fetched_pages"
    assert selection["denominator"] == 0

def test_sandbox_stage_marks_empty_rep_not_executed_before_candidate_validation(tmp_path) -> None:
    group = make_group(tmp_path)
    spec = spec_for(group)
    run_dir = tmp_path / "run"
    gdir = run_dir / "groups" / group.set_id
    gdir.mkdir(parents=True)
    (gdir / "generation_summary.json").write_text(json.dumps({
        "candidates": [{"candidate_index": 1, "transport_failure": False, "source_extracted": True}]
    }), encoding="utf-8")
    execute_sandbox_stage(spec, run_dir, [group.set_id])
    for rep in (1, 2):
        got = json.loads((gdir / "sandbox" / f"r{rep}" / "candidate_01.result.json").read_text(encoding="utf-8"))
        assert got["error_type"] == "no_fetched_pages"
        assert got["sandbox_status"] == "not_executed"

