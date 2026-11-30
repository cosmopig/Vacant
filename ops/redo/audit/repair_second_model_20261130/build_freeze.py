#!/usr/bin/env python3
"""Build the second-model-batch preregistration freeze record.

Differences from the replication-batch `build_freeze.py`:

1. The preregistration and audit paths are the second-model batch paths.
2. The input materials manifest is not newly fetched: it must be the archived
   replication manifest sha256 fixed in this batch design, and N is fixed at 80.
3. Model readback is slot-aware (`primary` or `backup`) rather than hard-coded
   to qwen/qwen3.5-9b.  Context is the actual parallel-2 maximum read back
   after requesting the currently advertised 131072; the freeze records the
   readback value rather than assuming the advertisement.  Parallel is fixed
   at 2, and ctx/engine must be identical on both hosts.
4. Each host readback additionally carries `gguf_sha256` and `gguf_size_bytes`.
   The primary model has no publisher sha256 in the design, so the fail-closed
   rule is exact host equality plus the fixed byte size; the backup model must
   also equal its pre-registered HF LFS sha256.
5. The wave-plan outer wrapper and smoke-timeout audit program are included in
   the frozen file hash set because they are new second-model batch machinery.
   The frozen replication wave generator itself remains unmodified and is also
   hash-recorded.

The script records hashes only. It does not copy or print private input paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
OUT = HERE / "freeze.json"

EXPECTED_HOSTS = ("1003", "1004")
REQUESTED_CTX = 131072
EXPECTED_PARALLEL = 2
EXPECTED_MATERIALS_MANIFEST_SHA256 = "8f24bcf9915a5cc353c022df96b814f701ae2c8b499830a9c8b125a0b8dd80be"
EXPECTED_EXCLUSION_SUMMARY_SHA256 = "d55b475658128c70780fa868d6fd456b32ac830b2ceb3b4ed255e1d48413ad07"

MODEL_SLOTS: dict[str, dict[str, Any]] = {
    "primary": {
        "slot": "primary",
        "selection": "google/gemma-4-e4b@q4_k_m",
        "load_model": "google/gemma-4-e4b",
        "family": "gemma4",
        "parameter_size_b": 7.5,
        "quantization": "Q4_K_M",
        "requested_ctx": REQUESTED_CTX,
        "parallel": EXPECTED_PARALLEL,
        "gguf_size_bytes": 6326918619,
        "gguf_sha256": None,
        "model_identity_rule": "readback model must start with google/gemma-4-e4b; GGUF sha256 must be identical on both hosts",
    },
    "backup": {
        "slot": "backup",
        "selection": "lmstudio-community/Meta-Llama-3.1-8B-Instruct-GGUF/Meta-Llama-3.1-8B-Instruct-Q4_K_M.gguf",
        "load_model": "lmstudio-community/Meta-Llama-3.1-8B-Instruct-GGUF",
        "family": "llama",
        "parameter_size_b": 8.03,
        "quantization": "Q4_K_M",
        "requested_ctx": REQUESTED_CTX,
        "parallel": EXPECTED_PARALLEL,
        "gguf_size_bytes": 4920739168,
        "gguf_sha256": "f2be3e1a239c12c9f3f01a962b11fb2807f8032fdb63b0a5502ea42ddef55e44",
        "model_identity_rule": "readback model must identify Meta Llama 3.1 8B Instruct; GGUF sha256 must equal the pre-registered HF LFS sha256 on both hosts",
    },
}

REPO_FILES = [
    "decisions/prereg/PREREG_20261130_LOCAL_REPAIR_SECOND_MODEL_DRAFT.md",
    "decisions/prereg/PREREG_20261130_LOCAL_REPAIR_REPLICATION_DRAFT.md",
    "decisions/prereg/PREREG_DRAFT_20261129_LOCAL_REPAIR_PILOT_ANNEX.md",
    "ops/redo/analysis/formal_analysis.py",
    "ops/redo/repair_materials/scorer_v2.py",
    "ops/redo/review/SCORER_V2_RULES_20261129.md",
    "ops/redo/repair_materials/formal_materials.py",
    "ops/redo/repair_materials/make_wave_plans.py",
    "ops/redo/repair_materials/make_wave_plans_second_model.py",
    "ops/redo/analysis/prompt_answer_leak_check.py",
    "ops/redo/analysis/c0_fetch_tokens.py",
    "ops/redo/analysis/smoke_timeout_audit.py",
    "ops/redo/repair_materials/realrev_slow_fetch.py",
    "ops/redo/repair_materials/realrev_formal_exclusions.py",
    "ops/redo/audit/repair_formal_20261129/b_cap.json",
    "ops/redo/audit/repair_formal_20261129/repair_path_sha.json",
    "ops/redo/audit/repair_formal_20261129/smoke_gate_inputs.json",
    "ops/redo/audit/repair_formal_20261129/exclusion_summary.json",
    "ops/redo/audit/repair_replication_20261130/exclusion_check_20261130T040234Z.json",
    "ops/d2/run_expT.py",
    "ops/d2/expT_feedback.py",
    "ops/redo/audit/repair_second_model_20261130/build_freeze.py",
]

DEFAULT_NOTE = (
    "第二模型批預註冊凍結紀錄；凍結時由交辦方執行產生。"
    "私密教材與排除摘要只記 sha256，不記路徑。"
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def model_identity_ok(slot: str, model: Any) -> bool:
    if not isinstance(model, str) or not model.strip():
        return False
    low = model.lower()
    if slot == "primary":
        return low.startswith("google/gemma-4-e4b")
    return "llama-3.1-8b-instruct" in low or "meta-llama-3.1-8b-instruct" in low


def validate_model_readback(raw: Any, slot: str) -> dict[str, Any]:
    if slot not in MODEL_SLOTS:
        raise ValueError("model slot must be primary or backup")
    expected_slot = dict(MODEL_SLOTS[slot])
    if not isinstance(raw, dict) or set(raw) != {"hosts"}:
        raise ValueError("model readback JSON must contain only the top-level 'hosts' object")
    hosts = raw["hosts"]
    if not isinstance(hosts, dict) or set(hosts) != set(EXPECTED_HOSTS):
        raise ValueError("model readback hosts must be exactly 1003 and 1004")
    expected_keys = {"model", "ctx", "parallel", "engine", "gguf_sha256", "gguf_size_bytes"}
    mismatches: list[dict[str, Any]] = []
    clean_hosts: dict[str, Any] = {}
    for host in EXPECTED_HOSTS:
        row = hosts[host]
        if not isinstance(row, dict) or set(row) != expected_keys:
            raise ValueError(f"model readback host {host} must contain exactly the six expected fields")
        clean_hosts[host] = dict(row)
        checks = {
            "parallel": expected_slot["parallel"],
            "gguf_size_bytes": expected_slot["gguf_size_bytes"],
        }
        for key, expected in checks.items():
            if row[key] != expected:
                mismatches.append({"host": host, "field": key, "expected": expected, "actual": row[key]})
        ctx = row["ctx"]
        if not isinstance(ctx, int) or isinstance(ctx, bool) or not 0 < ctx <= expected_slot["requested_ctx"]:
            mismatches.append({"host": host, "field": "ctx", "expected": "integer readback in 1..131072 after requesting the advertised maximum", "actual": row["ctx"]})
        if not isinstance(row["engine"], str) or not row["engine"].strip():
            mismatches.append({"host": host, "field": "engine", "expected": "non-empty engine readback", "actual": row["engine"]})
        if not model_identity_ok(slot, row["model"]):
            mismatches.append({"host": host, "field": "model", "expected": expected_slot["model_identity_rule"], "actual": row["model"]})
        if not isinstance(row["gguf_sha256"], str) or len(row["gguf_sha256"]) != 64:
            mismatches.append({"host": host, "field": "gguf_sha256", "expected": "64 lowercase hex chars", "actual": row["gguf_sha256"]})
        elif row["gguf_sha256"] != row["gguf_sha256"].lower():
            mismatches.append({"host": host, "field": "gguf_sha256", "expected": "lowercase hex", "actual": row["gguf_sha256"]})
        if expected_slot["gguf_sha256"] and row["gguf_sha256"] != expected_slot["gguf_sha256"]:
            mismatches.append({"host": host, "field": "gguf_sha256", "expected": expected_slot["gguf_sha256"], "actual": row["gguf_sha256"]})
    a, b = (clean_hosts["1003"], clean_hosts["1004"])
    for key in sorted(expected_keys):
        if a[key] != b[key]:
            mismatches.append({"host": "1003/1004", "field": key, "expected": "identical on both hosts", "actual": [a[key], b[key]]})
    return {
        "slot": slot,
        "expected": expected_slot,
        "hosts": clean_hosts,
        "matches_expected": not mismatches,
        "mismatches": mismatches,
    }


def input_summary(manifest_path: Path, exclusion_path: Path) -> dict[str, Any]:
    exclusion = load_json(exclusion_path)
    manifest_sha = sha256_file(manifest_path)
    exclusion_sha = sha256_file(exclusion_path)
    out: dict[str, Any] = {
        "materials_manifest_sha256": manifest_sha,
        "exclusion_summary_file_sha256": exclusion_sha,
        "materials_manifest_matches_preregistered_reuse": manifest_sha == EXPECTED_MATERIALS_MANIFEST_SHA256,
        "exclusion_summary_matches_replication": exclusion_sha == EXPECTED_EXCLUSION_SUMMARY_SHA256,
        "reused_replication_exclusion_check": {
            "sets_checked": 80,
            "title_comparisons": 240,
            "hits": 0,
        },
    }
    if isinstance(exclusion, dict):
        for key in ("schema", "excluded_count", "source_manifest_count", "excluded_titles_sha256"):
            if key in exclusion:
                out[key] = exclusion[key]
    return out


def extra_repo_files(paths: list[Path]) -> list[str]:
    out: list[str] = []
    repo_root = REPO_ROOT.resolve()
    for path in paths:
        resolved = Path(path).expanduser().resolve()
        try:
            rel = resolved.relative_to(repo_root).as_posix()
        except ValueError as exc:
            raise ValueError("extra freeze file is outside the repository") from exc
        if rel in REPO_FILES or rel in out:
            raise ValueError("extra freeze file duplicates an existing freeze entry")
        if not resolved.is_file():
            raise ValueError("extra freeze file is missing")
        out.append(rel)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--materials-manifest", required=True, type=Path, help="private reused materials manifest; only its sha256 is recorded")
    ap.add_argument("--exclusion-summary", required=True, type=Path, help="replication exclusion summary JSON; only hashes and counts are recorded")
    ap.add_argument("--model-readback", required=True, type=Path, help="JSON with hosts.1003/1004 model, ctx, parallel, engine, GGUF sha256 and size")
    ap.add_argument("--model-slot", choices=sorted(MODEL_SLOTS), required=True)
    ap.add_argument("--extra-repo-file", action="append", type=Path, default=[], help="additional repository file whose sha256 is recorded in files; repeatable")
    ap.add_argument("--frozen-utc", required=True, help="freeze timestamp supplied by the commissioning operator")
    ap.add_argument("--note", default=DEFAULT_NOTE)
    ap.add_argument("--output", type=Path, default=OUT)
    args = ap.parse_args(argv)

    missing_repo_files = [rel for rel in REPO_FILES if not (REPO_ROOT / rel).is_file()]
    if missing_repo_files:
        print("missing repository files: " + ", ".join(missing_repo_files), file=sys.stderr)
        return 2
    for path, label in (
        (args.materials_manifest, "materials manifest"),
        (args.exclusion_summary, "exclusion summary"),
        (args.model_readback, "model readback"),
    ):
        if not path.is_file():
            print(f"missing {label}", file=sys.stderr)
            return 2

    try:
        model_readback = validate_model_readback(load_json(args.model_readback), args.model_slot)
        inputs = input_summary(args.materials_manifest, args.exclusion_summary)
        extra_files = extra_repo_files(args.extra_repo_file)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"freeze input error: {exc}", file=sys.stderr)
        return 2

    if not inputs["materials_manifest_matches_preregistered_reuse"]:
        print(json.dumps({"error": "materials manifest is not the pre-registered reused replication manifest", "actual": inputs["materials_manifest_sha256"], "expected": EXPECTED_MATERIALS_MANIFEST_SHA256}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 2
    if not inputs["exclusion_summary_matches_replication"]:
        print(json.dumps({"error": "exclusion summary is not the replication summary", "actual": inputs["exclusion_summary_file_sha256"], "expected": EXPECTED_EXCLUSION_SUMMARY_SHA256}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 2
    if not model_readback["matches_expected"]:
        print(json.dumps({"error": "model readback differs from the selected second-model slot", "mismatches": model_readback["mismatches"]}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 2

    files = {rel: sha256_file(REPO_ROOT / rel) for rel in REPO_FILES}
    for rel in extra_files:
        files[rel] = sha256_file(REPO_ROOT / rel)
    doc = {
        "schema": "vacant.prereg_freeze/1",
        "frozen_utc": args.frozen_utc,
        "note": args.note,
        "files": files,
        "inputs": inputs,
        "model_readback": model_readback,
    }
    args.output.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.output.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
