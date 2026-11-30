"""Synthetic offline reuse tests for P-LLM; no model endpoints."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
PLLMDIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
if str(PLLMDIR) not in sys.path:
    sys.path.insert(0, str(PLLMDIR))

import pllm_run  # noqa: E402
from pllm_common import PllmError, sha256_file  # noqa: E402
from test_pllm_empty_pages import claims, make_group, spec_for  # noqa: E402


def reuse_run_dir(root: Path, run_id: str) -> Path:
    return root / "pllm_repairer_20261130" / "dev" / run_id


def make_source_run(root: Path, run_id: str, set_id: str, k: int = 3) -> Path:
    run = reuse_run_dir(root, run_id)
    gdir = run / "groups" / set_id
    gen = gdir / "generation"
    gen.mkdir(parents=True, exist_ok=True)
    rows = []
    for idx in range(1, k + 1):
        source = "import numpy\ndef extract_rows(page_html, row_labels):\n    return {}\n"
        (gen / f"candidate_{idx:02d}.py").write_text(source, encoding="utf-8")
        (gen / f"candidate_{idx:02d}.response.json").write_text(json.dumps({"candidate_index": idx}), encoding="utf-8")
        rows.append({
            "candidate_index": idx,
            "transport_failure": False,
            "source_extracted": True,
            "usage": {"input": idx, "output": idx + 10, "cache_creation": None, "cache_read": None},
        })
    (gdir / "prompt.txt").write_text("synthetic prompt\n", encoding="utf-8")
    (gdir / "generation_summary.json").write_text(json.dumps({
        "set": set_id,
        "host": "1003",
        "k_requested": k,
        "temperature": 0.7,
        "prompt_version": "v1",
        "prompt_meta": {"prompt_template_sha256": "x"},
        "infra_void": False,
        "candidates": rows,
        "generated_candidate_count": len(rows),
        "source_extracted_count": len(rows),
    }), encoding="utf-8")
    (run / "generation_aggregate.json").write_text(json.dumps({"generated_utc": "2026-11-30T00:00:00Z"}), encoding="utf-8")
    (run / "run_config_private.json").write_text(json.dumps({"dataset": "dev"}), encoding="utf-8")
    return run


def test_parse_reuse_runs_rejects_duplicates() -> None:
    assert pllm_run.parse_reuse_runs("a,b") == ["a", "b"]
    with pytest.raises(PllmError, match="duplicate"):
        pllm_run.parse_reuse_runs("a,a")


def test_reuse_index_rejects_same_group_in_two_runs(tmp_path) -> None:
    root = tmp_path / "private"
    make_source_run(root, "ra", "set_01")
    make_source_run(root, "rb", "set_01")
    spec = SimpleNamespace(name="dev", set_order=("set_01",))
    with pytest.raises(PllmError, match="multiple reuse runs"):
        pllm_run.index_reuse_runs(spec, root, ["ra", "rb"], [])


def test_prepare_reused_generation_filters_candidate_indices_by_requested_k(tmp_path) -> None:
    root = tmp_path / "private"
    src = make_source_run(root, "src", "set_01", k=3)
    out = reuse_run_dir(root, "out")
    spec = SimpleNamespace(name="dev", set_order=("set_01",))
    aggregate = pllm_run.prepare_reused_generation(spec, out, {"set_01": src}, ["set_01"], 2)
    summary = json.loads((out / "groups" / "set_01" / "generation_summary.json").read_text(encoding="utf-8"))
    assert [r["candidate_index"] for r in summary["candidates"]] == [1, 2]
    assert summary["k_requested"] == 2
    assert summary["reuse_source_k"] == 3
    assert summary["reused_from_run_id"] == "src"
    assert not (out / "groups" / "set_01" / "generation" / "candidate_03.py").exists()
    assert aggregate["candidate_count"] == 2
    assert aggregate["reuse_runs"] == ["src"]


def test_existing_sandbox_result_is_copied_instead_of_executing_candidate(tmp_path) -> None:
    root = tmp_path / "private"
    src = make_source_run(root, "src", "set_01", k=1)
    out = reuse_run_dir(root, "out")
    group = make_group(tmp_path / "input", set_id="set_01", pages=(("a.html",), ("b.html",)))
    spec = spec_for(group)
    pllm_run.prepare_reused_generation(spec, out, {"set_01": src}, ["set_01"], 1)
    candidate = out / "groups" / "set_01" / "generation" / "candidate_01.py"
    sha = sha256_file(candidate)
    for rep in (1, 2):
        result_dir = src / "groups" / "set_01" / "sandbox" / f"r{rep}"
        result_dir.mkdir(parents=True, exist_ok=True)
        (result_dir / "candidate_01.result.json").write_text(json.dumps({
            "ok": True,
            "merged": {"row one": "1 (0)", "row two": "2 (1)"},
            "candidate_sha256": sha,
        }), encoding="utf-8")
    got = pllm_run.execute_sandbox_stage(spec, out, ["set_01"], reuse_sources={"set_01": src})
    assert got["reused_results"] == 2
    assert got["new_executions"] == 0
    copied = json.loads((out / "groups" / "set_01" / "sandbox" / "r1" / "candidate_01.result.json").read_text(encoding="utf-8"))
    assert copied["ok"] is True
    assert copied["candidate_sha256"] == sha


def test_reuse_pipeline_never_loads_endpoints_or_generates(monkeypatch, tmp_path) -> None:
    root = tmp_path / "private"
    src = reuse_run_dir(root, "src") / "groups" / "set_01"
    src.mkdir(parents=True)
    (reuse_run_dir(root, "src") / "run_config_private.json").write_text(json.dumps({"dataset": "dev"}), encoding="utf-8")
    group = make_group(tmp_path / "input", set_id="set_01")
    spec = spec_for(group)
    monkeypatch.setattr(pllm_run, "private_base", lambda explicit=None: root)
    monkeypatch.setattr(pllm_run, "load_dataset_spec", lambda name, root_path: spec)
    (tmp_path / "audit").mkdir()
    monkeypatch.setattr(pllm_run, "AUDIT_DIR", tmp_path / "audit")

    def forbidden(*args, **kwargs):
        raise AssertionError("reuse mode touched model generation or endpoint state")

    monkeypatch.setattr(pllm_run, "load_endpoint_config", forbidden)
    monkeypatch.setattr(pllm_run, "read_current_model_state", forbidden)
    monkeypatch.setattr(pllm_run, "generate_dataset", forbidden)
    monkeypatch.setattr(pllm_run, "prepare_reused_generation", lambda *args, **kwargs: {"reused": True})
    monkeypatch.setattr(pllm_run, "sandbox_gate", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(pllm_run, "execute_sandbox_stage", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(pllm_run, "selection_stage", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(pllm_run, "rebuild_stage", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(pllm_run, "analyze_dataset", lambda *args, **kwargs: {"public": {"ok": True}, "private": {}})
    monkeypatch.setattr(pllm_run, "render_markdown", lambda public: "")
    monkeypatch.setattr(pllm_run, "append_dev_tuning_log", lambda *args, **kwargs: None)
    args = SimpleNamespace(
        set="dev", groups="", reuse_runs="src", run_id="out", k=1, temperature=0.7,
        tau=0.8, prompt_version="v1", models_json=None, engine_readback=None, private_root=root,
    )
    got = pllm_run.run_pipeline(args)
    assert got["generation"] == {"reused": True}
    assert json.loads((got["run_dir"] / "run_config_private.json").read_text(encoding="utf-8"))["reuse_runs"] == ["src"]
