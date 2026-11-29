#!/usr/bin/env python3
"""Build the replication-batch preregistration freeze record.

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

EXPECTED_MODEL_READBACK = {
    "model": "qwen/qwen3.5-9b",
    "ctx": 262144,
    "parallel": 2,
    "engine": "cuda12-avx2@2.73.0",
}
EXPECTED_HOSTS = ("1003", "1004")

REPO_FILES = [
    "decisions/prereg/PREREG_20261130_LOCAL_REPAIR_REPLICATION_DRAFT.md",
    "decisions/prereg/PREREG_DRAFT_20261129_LOCAL_REPAIR_PILOT_ANNEX.md",
    "ops/redo/analysis/formal_analysis.py",
    "ops/redo/repair_materials/scorer_v2.py",
    "ops/redo/review/SCORER_V2_RULES_20261129.md",
    "ops/redo/repair_materials/formal_materials.py",
    "ops/redo/repair_materials/make_wave_plans.py",
    "ops/redo/analysis/prompt_answer_leak_check.py",
    "ops/redo/analysis/c0_fetch_tokens.py",
    "ops/redo/repair_materials/realrev_slow_fetch.py",
    "ops/redo/repair_materials/realrev_formal_exclusions.py",
    "ops/redo/audit/repair_formal_20261129/b_cap.json",
    "ops/redo/audit/repair_formal_20261129/repair_path_sha.json",
    "ops/redo/audit/repair_formal_20261129/smoke_gate_inputs.json",
    "ops/redo/audit/repair_formal_20261129/exclusion_summary.json",
    "ops/d2/run_expT.py",
    "ops/d2/expT_feedback.py",
    "ops/redo/audit/repair_replication_20261130/build_freeze.py",
    "ops/redo/audit/repair_replication_20261130/FREEZE_FIELDS.md",
]

DEFAULT_NOTE = (
    "獨立複製批預註冊凍結紀錄；凍結時由交辦方執行產生。"
    "私密教材與排除摘要只記 sha256，不記路徑。"
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_model_readback(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) != {"hosts"}:
        raise ValueError("model readback JSON must contain only the top-level 'hosts' object")
    hosts = raw["hosts"]
    if not isinstance(hosts, dict) or set(hosts) != set(EXPECTED_HOSTS):
        raise ValueError("model readback hosts must be exactly 1003 and 1004")
    mismatches: list[dict[str, Any]] = []
    clean_hosts: dict[str, Any] = {}
    expected_keys = set(EXPECTED_MODEL_READBACK)
    for host in EXPECTED_HOSTS:
        row = hosts[host]
        if not isinstance(row, dict) or set(row) != expected_keys:
            raise ValueError(f"model readback host {host} must contain exactly the four expected fields")
        clean_hosts[host] = dict(row)
        for key, expected in EXPECTED_MODEL_READBACK.items():
            if row[key] != expected:
                mismatches.append({"host": host, "field": key, "expected": expected, "actual": row[key]})
    return {
        "expected": dict(EXPECTED_MODEL_READBACK),
        "hosts": clean_hosts,
        "matches_formal_batch": not mismatches,
        "mismatches": mismatches,
    }


def input_summary(manifest_path: Path, exclusion_path: Path) -> dict[str, Any]:
    exclusion = load_json(exclusion_path)
    out: dict[str, Any] = {
        "materials_manifest_sha256": sha256_file(manifest_path),
        "exclusion_summary_file_sha256": sha256_file(exclusion_path),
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
    ap.add_argument("--materials-manifest", required=True, type=Path, help="private materials manifest; only its sha256 is recorded")
    ap.add_argument("--exclusion-summary", required=True, type=Path, help="private or public exclusion summary JSON; only hashes and counts are recorded")
    ap.add_argument("--model-readback", required=True, type=Path, help="JSON with hosts.1003/1004 model, ctx, parallel, engine")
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
        model_readback = validate_model_readback(load_json(args.model_readback))
        inputs = input_summary(args.materials_manifest, args.exclusion_summary)
        extra_files = extra_repo_files(args.extra_repo_file)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"freeze input error: {exc}", file=sys.stderr)
        return 2

    if not model_readback["matches_formal_batch"]:
        print(json.dumps({"error": "model readback differs from formal batch", "mismatches": model_readback["mismatches"]}, ensure_ascii=False, indent=1), file=sys.stderr)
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
