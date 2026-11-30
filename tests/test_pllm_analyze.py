"""Small statistical-output tests for P-LLM analysis helpers."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

import pllm_analyze  # noqa: E402


def test_required_formal_analysis_constants_are_checked() -> None:
    pllm_analyze.check_statistical_constants()
    assert pllm_analyze.FA.PERMUTATION_REPLICATES == 10000
    assert pllm_analyze.FA.PERMUTATION_SEED == 20261130
    assert pllm_analyze.FA.BOOTSTRAP_REPLICATES == 2000
    assert pllm_analyze.FA.BOOTSTRAP_SEED == 20261129


def test_fixed_sentence_categories_are_exact_and_dev_has_none() -> None:
    pos = pllm_analyze.fixed_sentence(0.2, 0.049, "confirm")
    neg = pllm_analyze.fixed_sentence(-0.2, 0.049, "confirm")
    none = pllm_analyze.fixed_sentence(0.19, 0.049, "confirm")
    dev = pllm_analyze.fixed_sentence(1.0, 0.0001, "dev")
    assert pos["sentence"] == "模型自寫程式的修復勝過逐行重寫"
    assert neg["sentence"] == "模型自寫程式的修復不如逐行重寫"
    assert none["sentence"] == "沒有量到差別"
    assert dev["sentence"] is None


def test_comparison_statistics_reuses_required_replicate_counts() -> None:
    rows = [{"diff": 1}, {"diff": 0}, {"diff": -1}, {"diff": 2}]
    got = pllm_analyze.comparison_statistics(rows)
    assert got["n_groups"] == 4
    assert got["point_estimate"] == 0.5
    assert got["permutation"]["replicates"] == 10000
    assert got["permutation"]["seed"] == 20261130
    assert got["bootstrap_95"]["replicates"] == 2000
    assert got["bootstrap_95"]["seed"] == 20261129


def test_token_fields_without_endpoint_values_are_unknown_not_zero(tmp_path) -> None:
    import json
    run = tmp_path / "run"
    gdir = run / "groups" / "set_x"
    for rep in (1, 2):
        out = gdir / "sandbox" / f"r{rep}"
        out.mkdir(parents=True)
        (out / "candidate_01.result.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    gdir.mkdir(parents=True, exist_ok=True)
    (gdir / "generation_summary.json").write_text(json.dumps({
        "candidates": [{
            "candidate_index": 1,
            "transport_failure": False,
            "usage": {"input": 5, "output": 7, "cache_creation": None, "cache_read": None},
        }]
    }), encoding="utf-8")
    got = pllm_analyze.sandbox_and_generation_metrics(run, ["set_x"])
    assert got["token_totals"]["input"] == {"sum": 5, "known_count": 1, "unknown_count": 0}
    assert got["token_totals"]["cache_creation"]["sum"] == "UNKNOWN"
    assert got["token_totals"]["cache_read"]["sum"] == "UNKNOWN"
    assert got["cache_inclusive_input_total"] == "UNKNOWN"
    assert got["per_group_tokens"]["set_x"]["tokens"]["output"]["sum"] == 7
    assert got["executable_candidates"] == 1
