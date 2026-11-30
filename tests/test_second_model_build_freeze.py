"""Validation tests for the second-model freeze builder."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.audit.repair_second_model_20261130.build_freeze import validate_model_readback  # noqa: E402


def row(model: str, sha: str, size: int) -> dict:
    return {
        "model": model,
        "ctx": 131072,
        "parallel": 2,
        "engine": "cuda12-avx2@2.73.0",
        "gguf_sha256": sha,
        "gguf_size_bytes": size,
    }


def test_primary_requires_matching_sha_and_size_but_no_preset_sha() -> None:
    sha = "a" * 64
    doc = {"hosts": {"1003": row("google/gemma-4-e4b", sha, 6326918619), "1004": row("google/gemma-4-e4b", sha, 6326918619)}}
    out = validate_model_readback(doc, "primary")
    assert out["matches_expected"] is True
    assert out["mismatches"] == []


def test_primary_rejects_host_sha_mismatch() -> None:
    doc = {"hosts": {"1003": row("google/gemma-4-e4b", "a" * 64, 6326918619), "1004": row("google/gemma-4-e4b", "b" * 64, 6326918619)}}
    out = validate_model_readback(doc, "primary")
    assert out["matches_expected"] is False
    assert any(x["field"] == "gguf_sha256" for x in out["mismatches"])


def test_backup_requires_preregistered_hf_lfs_sha() -> None:
    good = "f2be3e1a239c12c9f3f01a962b11fb2807f8032fdb63b0a5502ea42ddef55e44"
    doc = {"hosts": {"1003": row("Meta-Llama-3.1-8B-Instruct-Q4_K_M", good, 4920739168), "1004": row("Meta-Llama-3.1-8B-Instruct-Q4_K_M", good, 4920739168)}}
    assert validate_model_readback(doc, "backup")["matches_expected"] is True
    bad = {"hosts": {"1003": row("Meta-Llama-3.1-8B-Instruct-Q4_K_M", "a" * 64, 4920739168), "1004": row("Meta-Llama-3.1-8B-Instruct-Q4_K_M", "a" * 64, 4920739168)}}
    assert validate_model_readback(bad, "backup")["matches_expected"] is False

def test_parallel2_ctx_readback_is_recorded_without_assuming_advertised_maximum() -> None:
    sha = "a" * 64
    doc = {"hosts": {"1003": row("google/gemma-4-e4b", sha, 6326918619), "1004": row("google/gemma-4-e4b", sha, 6326918619)}}
    for host in doc["hosts"].values():
        host["ctx"] = 65536
    out = validate_model_readback(doc, "primary")
    assert out["matches_expected"] is True
    assert out["hosts"]["1003"]["ctx"] == 65536


def test_engine_must_be_nonempty_and_identical_across_hosts() -> None:
    sha = "a" * 64
    doc = {"hosts": {"1003": row("google/gemma-4-e4b", sha, 6326918619), "1004": row("google/gemma-4-e4b", sha, 6326918619)}}
    doc["hosts"]["1004"]["engine"] = "cuda12-avx2@2.74.0"
    out = validate_model_readback(doc, "primary")
    assert out["matches_expected"] is False
    assert any(x["field"] == "engine" for x in out["mismatches"])

