"""Formal-batch per-set materials pipeline.

Input is one completed realrev slow-fetch journal plus its frozen cycle-0 files.
The fixed entry points are ``process_set`` (one group) and ``finalize`` (the
cutoff-selected merged manifest).  Output stays in the caller-provided private
materials root; this module never reads or writes answer data in the repo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from . import audit_validity as AV
    from . import generator as G
    from .exclusion import canonical_title
    from .freezer import freeze_dataset, validate_dataset
except ImportError:  # direct script execution
    import audit_validity as AV  # type: ignore
    import generator as G  # type: ignore
    from exclusion import canonical_title  # type: ignore
    from freezer import freeze_dataset, validate_dataset  # type: ignore

FORMAL_PIPELINE_SCHEMA = "vacant.repair.formal_materials_validity/1"
EXCLUDED_TITLES_SHA256_PREFIX = "d875d9b9"
FINAL_DIRNAME = "final"
MAX_CLAIMS_PER_SET = 20
VALID_SCORER_VERSIONS = ("v2.1", "v2")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_write(path: Path, payload: Any) -> str:
    data = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _sha256_bytes(data)


def _parse_utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)


def load_exclusion_titles(path: Path) -> tuple[set[str], str]:
    raw = path.read_bytes()
    sha = _sha256_bytes(raw)
    payload = json.loads(raw.decode("utf-8"))
    if isinstance(payload, dict):
        values = payload.get("titles") or payload.get("excluded_titles") or []
    elif isinstance(payload, list):
        values = payload
    else:
        values = []
    titles = {canonical_title(str(x)) for x in values}
    return titles, sha


def load_completed_set(fetch_root: Path, set_name: str) -> dict[str, Any]:
    journal_path = fetch_root / ".resume" / f"{set_name}.json"
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    entry = journal.get("entry") or {}
    if entry.get("set") != set_name:
        raise ValueError("journal set name mismatch")
    return {"journal_path": journal_path, "journal": journal, "entry": entry}


def completed_sets(fetch_root: Path) -> list[str]:
    resume = fetch_root / ".resume"
    out: list[str] = []
    if not resume.is_dir():
        return out
    for path in sorted(resume.glob("set_*.json")):
        name = path.stem
        if (fetch_root / "sets" / name).is_dir():
            out.append(name)
    return sorted(set(out), key=lambda x: int(x.rsplit("_", 1)[-1]) if x.rsplit("_", 1)[-1].isdigit() else x)


def derive_set_materials(entry: dict[str, Any], fetch_root: Path, out_root: Path) -> dict[str, Any]:
    """Recreate the run2c derive_v2 transformation for one completed group."""
    set_name = str(entry["set"])
    pages = []
    cycle_revisions = entry.get("revisions") or []
    if not cycle_revisions:
        raise ValueError("missing cycle revisions")
    revs = cycle_revisions[0]
    for filename in entry.get("pages") or []:
        rev = revs.get(filename)
        if not rev:
            raise ValueError("missing cycle-0 revision")
        html_path = fetch_root / "sets" / set_name / "cycle_0" / "site" / filename
        if not html_path.is_file():
            raise ValueError("missing cycle-0 html")
        pages.append(
            G.PageInput(
                title=str(rev["title"]),
                html=html_path.read_text(encoding="utf-8", errors="replace"),
                revid=int(rev["revid"]),
                timestamp=str(rev["timestamp"]),
                filename=str(filename),
            )
        )
    tmp_out = out_root / "_derive_tmp" / set_name
    built = G.build_materials(
        pages,
        tmp_out,
        set_name=set_name,
        max_claims_per_page=8,
        extractor=G.extract_football_career_claims,
    )
    set_entry = built["sets"][0]
    # Preserve the realrev cap: at most 8 per page, then trailing rows to <=20.
    if len(set_entry["claims"]) > MAX_CLAIMS_PER_SET:
        keep = set_entry["claims"][:MAX_CLAIMS_PER_SET]
        for i, claim in enumerate(keep, 1):
            claim["id"] = f"c{i:02d}"
        set_entry["claims"] = keep
        set_entry["truth"] = [{c["id"]: c["answer"]["display"] for c in keep}]
        template_path = tmp_out / "sets" / set_name / "template.md"
        lines = template_path.read_text(encoding="utf-8").splitlines()
        template_path.write_text(
            "\n".join(lines[:4] + [f"{c['template_line']}____" for c in keep]) + "\n",
            encoding="utf-8",
        )
    set_entry["domain"] = "table_multi_row football career statistics"
    set_entry["material_class"] = "A"
    set_entry["articles_per_set"] = 3
    set_entry["claims_per_article"] = "up to 8"
    set_entry["selection_provenance"] = (
        "formal slow-fetch fixed order; cycle-0 answer keys regenerated with repair-materials football extractor"
    )
    dest = out_root / "sets" / set_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(tmp_out / "sets" / set_name), str(dest))
    shutil.rmtree(out_root / "_derive_tmp", ignore_errors=True)
    return set_entry


def write_single_manifest(set_entry: dict[str, Any], out_root: Path) -> dict[str, Any]:
    manifest = {
        "schema": G.MANIFEST_SCHEMA,
        "generator": G.GENERATOR_ID + " formal-from-realrev-cycle0",
        "answer_key_version": G.ANSWER_KEY_VERSION,
        "n_sets": 1,
        "window": {"mode": "cycle0_only", "source_realrev_window": "formal_frozen_cycles"},
        "selection": {
            "method": "formal fetch completion order; fixed exclusion list checked before acceptance",
            "source_generator": "realrev_slow_fetch",
        },
        "sets": [set_entry],
    }
    _json_write(out_root / "manifest.json", manifest)
    freeze_dataset(out_root)
    return manifest


def check_formal_set(
    materials_root: Path,
    *,
    exclusion_titles: set[str],
    revision_titles: list[str],
) -> dict[str, Any]:
    """Fixed mechanical validity entry point for one derived formal group.

    The return object has stable pass/fail fields.  Public fields are counts,
    hashes, and abstract control names only.
    """
    root = Path(materials_root)
    errors, payload = validate_dataset(root)
    manifest = payload.get("manifest") or json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    rows = AV.generate_calibration_rows(manifest) if not errors else []
    controls = AV.synthetic_controls(rows) if rows else {
        "failed": 1,
        "false_accepts": 1,
        "false_rejects": 1,
        "parse_error_excluded": 0,
        "versions": {},
    }
    pattern_table, artifact_hits = AV.build_pattern_table(manifest) if not errors else ([], 1)
    reloc = AV.relocation_errors(manifest, root) if not errors else 1
    overlap = sum(1 for title in revision_titles if canonical_title(title) in exclusion_titles)
    parse_error_rows = sum(1 for row in rows if row.get("scorer_verdict") == "parse_error")
    v21 = (controls.get("versions") or {}).get("v2.1") or controls
    v2 = (controls.get("versions") or {}).get("v2") or {}
    checks = {
        "dataset_shape": {"passed": not errors, "error_count": len(errors)},
        "answer_key_to_cycle0": {"passed": reloc == 0, "relocation_errors": reloc},
        "artifact_scan": {"passed": artifact_hits == 0, "artifact_hits": artifact_hits},
        "synthetic_controls_v21": {
            "passed": v21.get("failed") == 0 and controls.get("false_accepts") == 0 and controls.get("false_rejects") == 0,
            "failed": v21.get("failed"),
            "false_accepts": v21.get("false_accepts"),
            "false_rejects": v21.get("false_rejects"),
        },
        "synthetic_controls_v2_sensitivity": {
            "passed": v2.get("failed") == 0 and v2.get("false_accepts") == 0 and v2.get("false_rejects") == 0,
            "failed": v2.get("failed"),
            "false_accepts": v2.get("false_accepts"),
            "false_rejects": v2.get("false_rejects"),
        },
        "exclusion_zero_overlap": {"passed": overlap == 0, "overlap_count": overlap},
        "parse_error_count": {"passed": True, "rows": parse_error_rows},
    }
    passed = all(bool(x.get("passed")) for x in checks.values())
    return {
        "schema": FORMAL_PIPELINE_SCHEMA,
        "set": (manifest.get("sets") or [{}])[0].get("set"),
        "passed": passed,
        "fail": not passed,
        "checks": checks,
        "scorer_versions": {"primary": "v2.1", "sensitivity": "v2"},
        "counts": {
            "claims": sum(len(s.get("claims") or []) for s in manifest.get("sets") or []),
            "pattern_rows": len(pattern_table),
        },
        "parse_error_rows": parse_error_rows,
        "reject_reasons": sorted(k for k, v in checks.items() if not v.get("passed")),
    }


def _rejected_record(set_name: str, result: dict[str, Any] | None, reason: str) -> dict[str, Any]:
    return {
        "schema": "vacant.repair.formal_materials_reject/1",
        "set": set_name,
        "reason": reason,
        "validity_passed": bool(result and result.get("passed")),
        "reject_reasons": sorted((result or {}).get("reject_reasons") or [reason]),
    }


def _append_reject_once(path: Path, record: dict[str, Any]) -> None:
    existing = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    existing.add(json.loads(line).get("set"))
                except Exception:
                    pass
    if record["set"] in existing:
        return
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def process_set(
    *,
    fetch_root: Path,
    materials_root: Path,
    set_name: str,
    exclusion_path: Path,
) -> dict[str, Any]:
    """Process one completed formal group and return its value-free status."""
    fetch_root = Path(fetch_root)
    materials_root = Path(materials_root)
    exclusion_titles, exclusion_sha = load_exclusion_titles(Path(exclusion_path))
    if not exclusion_sha.startswith(EXCLUDED_TITLES_SHA256_PREFIX):
        result = {"passed": False, "reject_reasons": ["exclusion_manifest_sha_mismatch"]}
        _append_reject_once(materials_root / "rejected.jsonl", _rejected_record(set_name, result, "exclusion_manifest_sha_mismatch"))
        return result | {"set": set_name}

    loaded = load_completed_set(fetch_root, set_name)
    entry = loaded["entry"]
    revision_titles = [str((loaded["entry"].get("revisions") or [{}])[0].get(fn, {}).get("title") or "") for fn in entry.get("pages") or []]
    target = materials_root / set_name
    rejected = materials_root / "rejected.jsonl"
    try:
        if target.exists():
            validity = json.loads((target / "validity.json").read_text(encoding="utf-8"))
        else:
            staging_parent = materials_root / ".work"
            staging_parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=f"{set_name}.", dir=staging_parent) as td:
                stage = Path(td) / "materials"
                stage.mkdir()
                set_entry = derive_set_materials(entry, fetch_root, stage)
                manifest = write_single_manifest(set_entry, stage)
                validity = check_formal_set(stage, exclusion_titles=exclusion_titles, revision_titles=revision_titles)
                validity["input"] = {
                    "journal_sha256": _sha256_bytes(loaded["journal_path"].read_bytes()),
                    "written_utc": loaded["journal"].get("written_utc"),
                    "excluded_titles_sha256": exclusion_sha,
                }
                _json_write(stage / "validity.json", validity)
                rows = AV.generate_calibration_rows(manifest)
                private_root = stage / "validity_private"
                public_root = stage / "validity_audit"
                private_root.mkdir(parents=True, exist_ok=True)
                public_root.mkdir(parents=True, exist_ok=True)
                _json_write(private_root / "calibration_rows.json", rows)
                _json_write(private_root / "manual_sample_seed.json", {"seed": AV.SEED, "note": "manual review is separate; not part of mechanical pass"})
                _json_write(public_root / "synthetic_controls.json", AV.synthetic_controls(rows))
                if validity["passed"]:
                    shutil.move(str(stage), str(target))
        if not validity.get("passed"):
            _append_reject_once(rejected, _rejected_record(set_name, validity, "validity_failed"))
        return dict(validity)
    except Exception as exc:
        result = {
            "schema": FORMAL_PIPELINE_SCHEMA,
            "set": set_name,
            "passed": False,
            "fail": True,
            "reject_reasons": ["processing_exception"],
            "error_type": type(exc).__name__,
        }
        _append_reject_once(rejected, _rejected_record(set_name, result, "processing_exception"))
        return result


def process_completed(
    *,
    fetch_root: Path,
    materials_root: Path,
    exclusion_path: Path,
) -> dict[str, Any]:
    materials_root = Path(materials_root)
    materials_root.mkdir(parents=True, exist_ok=True)
    results = []
    for set_name in completed_sets(Path(fetch_root)):
        results.append(
            process_set(
                fetch_root=Path(fetch_root),
                materials_root=materials_root,
                set_name=set_name,
                exclusion_path=Path(exclusion_path),
            )
        )
    passed = sorted(str(r.get("set")) for r in results if r.get("passed"))
    rejected = sorted(str(r.get("set")) for r in results if not r.get("passed"))
    summary = {
        "schema": "vacant.repair.formal_materials_process_summary/1",
        "completed_input_sets": len(results),
        "passed_count": len(passed),
        "rejected_count": len(rejected),
        "passed_sets": passed,
        "rejected_sets": rejected,
    }
    _json_write(materials_root / "process_summary.json", summary)
    return summary


def finalize(
    *,
    fetch_root: Path,
    materials_root: Path,
    cutoff: str,
) -> dict[str, Any]:
    """Build the deterministic merged manifest from passing groups at cutoff."""
    fetch_root = Path(fetch_root)
    materials_root = Path(materials_root)
    cutoff_dt = _parse_utc(cutoff)
    eligible: list[tuple[int, str]] = []
    for set_name in completed_sets(fetch_root):
        journal_path = fetch_root / ".resume" / f"{set_name}.json"
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        written = journal.get("written_utc")
        validity_path = materials_root / set_name / "validity.json"
        if not written or _parse_utc(str(written)) > cutoff_dt or not validity_path.is_file():
            continue
        validity = json.loads(validity_path.read_text(encoding="utf-8"))
        if validity.get("passed"):
            seq = int(set_name.rsplit("_", 1)[-1])
            eligible.append((seq, set_name))
    eligible.sort()
    final = materials_root / FINAL_DIRNAME
    if final.exists():
        raise FileExistsError("final directory already exists")
    final.mkdir(parents=True)
    entries = []
    for seq, set_name in eligible:
        src_root = materials_root / set_name
        manifest = json.loads((src_root / "manifest.json").read_text(encoding="utf-8"))
        entries.extend(manifest.get("sets") or [])
        shutil.copytree(src_root / "sets" / set_name, final / "sets" / set_name)
    merged = {
        "schema": G.MANIFEST_SCHEMA,
        "generator": G.GENERATOR_ID + " formal-final-cutoff",
        "answer_key_version": G.ANSWER_KEY_VERSION,
        "n_sets": len(entries),
        "window": {"mode": "cycle0_only", "cutoff": cutoff},
        "selection": {
            "method": "passing groups sorted by fetch completion sequence at fixed cutoff",
            "completion_sequences": [seq for seq, _ in eligible],
        },
        "sets": entries,
    }
    _json_write(final / "manifest.json", merged)
    frozen = freeze_dataset(final)
    summary = {
        "schema": "vacant.repair.formal_materials_finalize/1",
        "cutoff": cutoff,
        "n_sets": len(entries),
        "completion_sequences": [seq for seq, _ in eligible],
        "set_names": [name for _, name in eligible],
        "manifest_sha256": frozen["manifest_sha256"],
    }
    _json_write(final / "finalize.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fetch-root", type=Path, required=True)
    ap.add_argument("--materials-root", type=Path, required=True)
    ap.add_argument("--excluded-titles", type=Path, required=True)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--set", dest="set_name")
    ap.add_argument("--finalize", action="store_true")
    ap.add_argument("--cutoff")
    args = ap.parse_args(argv)

    payload: dict[str, Any] = {}
    if args.set_name:
        payload["set_result"] = process_set(
            fetch_root=args.fetch_root,
            materials_root=args.materials_root,
            set_name=args.set_name,
            exclusion_path=args.excluded_titles,
        )
    elif args.all:
        payload["process_summary"] = process_completed(
            fetch_root=args.fetch_root,
            materials_root=args.materials_root,
            exclusion_path=args.excluded_titles,
        )
    if args.finalize:
        if not args.cutoff:
            ap.error("--finalize requires --cutoff")
        payload["finalize"] = finalize(
            fetch_root=args.fetch_root,
            materials_root=args.materials_root,
            cutoff=args.cutoff,
        )
    if not payload:
        ap.error("specify --set, --all, and/or --finalize")
    print(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
