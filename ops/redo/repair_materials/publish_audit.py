"""Publish the value-free pilot audit package into the repository."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

PROGRAM_FILES = [
    "ops/redo/repair_materials/exclusion.py",
    "ops/redo/repair_materials/fetcher.py",
    "ops/redo/repair_materials/generator.py",
    "ops/redo/repair_materials/freezer.py",
    "ops/redo/repair_materials/validity.py",
    "ops/redo/repair_materials/pilot_pipeline.py",
    "ops/redo/repair_materials/audit_validity.py",
    "ops/redo/repair_materials/publish_audit.py",
]
SPEC_FILE = "ops/redo/review/SPEC_DRAFT_20261129_REPAIR_MATERIALS.md"
LAUNCH_FILE = "ops/redo/LAUNCH_CHECKS.md"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def publish(private_root: Path, public_root: Path, repo_root: Path) -> dict[str, Any]:
    private_root = Path(private_root)
    public_root = Path(public_root)
    repo_root = Path(repo_root)
    build = read_json(private_root / "build_summary.json")
    validity = read_json(public_root / "validity_summary.json")

    exclusion_public = {
        "schema": "vacant.repair.exclusion_public/1",
        "excluded_count": build["exclusion"]["excluded_count"],
        "source_manifest_count": build["exclusion"]["source_manifest_count"],
        "excluded_titles_sha256": build["exclusion"]["excluded_titles_sha256"],
    }
    write_json(public_root / "exclusion_summary.json", exclusion_public)
    write_json(public_root / "build_summary.json", build)

    program_hashes = {
        "schema": "vacant.repair.program_hashes/1",
        "programs": {name: sha256_file(repo_root / name) for name in PROGRAM_FILES},
        "spec_sha256": sha256_file(repo_root / SPEC_FILE),
        "launch_checks_sha256": sha256_file(repo_root / LAUNCH_FILE),
    }
    write_json(public_root / "program_hashes.json", program_hashes)

    dist = build["class_distribution"]
    claims = build["claims_by_class"]
    pages = build["pages_by_class"]
    network = build["network"]
    manual_counts = validity["manual_sample_counts"]
    class_errors = validity["class_error_summary"]

    def rates(cls: str) -> tuple[float | None, float | None, float | None, float | None]:
        row = class_errors.get(cls, {})
        return (
            row.get("false_reject_rate"),
            row.get("false_reject_upper95_one_sided"),
            row.get("false_accept_rate"),
            row.get("false_accept_upper95_one_sided"),
        )

    lines = [
        "# Repair pilot materials validity audit — 2026-11-29",
        "",
        "This package is value-free: it contains no article titles, answer values, candidate values, private paths, or source URLs. The source domain used by the fetcher was `en.wikipedia.org` through the MediaWiki API path `/w/api.php` only.",
        "",
        "## Frozen inputs",
        "",
        f"- Exclusion list: {exclusion_public['excluded_count']} titles from {exclusion_public['source_manifest_count']} source manifests; SHA-256 `{exclusion_public['excluded_titles_sha256']}`.",
        f"- Pilot manifest SHA-256 `{build['manifest_sha256']}`; cycle-0 `t0` `{build['t0']}`; selection seed `{build['selection_seed']}`.",
        f"- Class distribution: A={dist.get('A', 0)}, B={dist.get('B', 0)}, C={dist.get('C', 0)} sets (target 4/4/4).",
        f"- Pages/claims: A {pages.get('A', 0)}/{claims.get('A', 0)}, B {pages.get('B', 0)}/{claims.get('B', 0)}, C {pages.get('C', 0)}/{claims.get('C', 0)}.",
        f"- Final build-pass client counters: {network['network_requests']} uncached network requests, {network['cache_hits']} cache hits (earlier candidate-scan responses were reused from the private cache).",
        "",
        "## Validity gate",
        "",
        f"- Zero overlap with exclusion list: `{validity['zero_overlap_with_exclusions']}`.",
        f"- Incidental-text hits in answer keys: {validity['incidental_text_hits']}.",
        f"- Relocation errors: {validity['relocation_errors']}; missing API provenance entries: {validity.get('api_provenance_missing', 0)}.",
        f"- Synthetic controls: {validity['synthetic_controls_failed']} failed; false accepts {validity['synthetic_false_accepts']}, false rejects {validity['synthetic_false_rejects']}.",
        f"- Manual calibration sample sizes (correct/non-correct buckets): A {manual_counts['A']['correct_bucket']}/{manual_counts['A']['noncorrect_bucket']}, B {manual_counts['B']['correct_bucket']}/{manual_counts['B']['noncorrect_bucket']}, C {manual_counts['C']['correct_bucket']}/{manual_counts['C']['noncorrect_bucket']}.",
    ]
    for cls in ("A", "B", "C"):
        fr, fru, fa, fau = rates(cls)
        lines.append(
            f"- Class {cls}: false-reject {fr} (upper95 {fru}); false-accept {fa} (upper95 {fau})."
        )
    lines.extend([
        f"- Fields over 5% and marked unused: {validity['unused_fields_over_5pct']}.",
        f"- Parse errors counted separately, not treated as wrong: {validity['parse_error_rows_all_calibration']} in all calibration rows; sampled parse-error rows A {validity.get('parse_error_sample_counts', {}).get('A', 0)}, B {validity.get('parse_error_sample_counts', {}).get('B', 0)}, C {validity.get('parse_error_sample_counts', {}).get('C', 0)}; excluded from semantic controls {validity.get('synthetic_parse_error_excluded', 0)}.",
        "",
        "## Result",
        "",
        f"**Validity check passed: `{validity['passed']}`.**",
        "",
        "Calibration method: no agent output existed. Must-pass rows were legal rewrites (format, scale expansion, date rendering, case, separators, or set order); must-fail rows were wrong scale/currency/sign/order/missing-element/unit/period/date perturbations. Human labels are therefore assigned by construction before scoring, and the private row-level value sample is stored only in the private materials directory.",
        "",
        "Machine-readable details: `build_summary.json`, `exclusion_summary.json`, `field_pattern_table.json`, `synthetic_controls.json`, `manual_review_rows.json`, `manual_review_summary.json`, `validity_summary.json`, `program_hashes.json`.",
    ])
    (public_root / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"published": True, "passed": validity["passed"], "public_files": 9}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private-root", type=Path, required=True)
    ap.add_argument("--public-out", type=Path, required=True)
    ap.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = ap.parse_args(argv)
    print(json.dumps(publish(args.private_root, args.public_out, args.repo_root), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
