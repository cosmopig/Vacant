"""Offline tests for the formal realrev exclusion-list builder."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import realrev_formal_exclusions as EXC  # noqa: E402


def write_manifest(path: Path, titles: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "set": "set_01",
        "revisions": [
            {f"page{index}.html": {"title": _title, "revid": index + 1, "timestamp": "2026-01-01T00:00:00Z"}}
            for index, _title in enumerate(titles)
        ],
        "claims": [{"entity": title} for title in titles],
    }
    path.write_text(json.dumps({"sets": [entry]}, ensure_ascii=False) + "\n", encoding="utf-8")


def test_formal_exclusions_scan_sources_skip_cache_and_output(tmp_path):
    private = tmp_path / "private"
    write_manifest(private / "realrev_source" / "manifest.json", ["first_synthetic"])
    write_manifest(private / "realrev_source" / "nested" / "manifest.json", ["second_synthetic"])
    write_manifest(private / "repairmat_source" / "materials" / "manifest.json", ["third_synthetic"])
    write_manifest(private / "realrev_source_cache" / "manifest.json", ["cache_only_synthetic"])

    out_dir = private / "realrev_output"
    write_manifest(out_dir / "manifest.json", ["output_only_synthetic"])

    summary = EXC.build_formal_exclusions(private, out_dir)
    excluded_path = out_dir / EXC.EXCLUDED_TITLES_NAME
    excluded = json.loads(excluded_path.read_text(encoding="utf-8"))

    assert excluded == ["First synthetic", "Second synthetic", "Third synthetic"]
    assert summary["excluded_count"] == 3
    assert summary["source_manifest_count"] == 3
    assert len(summary["excluded_titles_sha256"]) == 64
    assert "synthetic" not in json.dumps(summary).lower()
    assert (out_dir / EXC.SUMMARY_NAME).is_file()


def test_titles_from_manifest_requires_usable_title_fields(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"sets": [{"set": "set_01", "claims": []}]}), encoding="utf-8")
    try:
        EXC.titles_from_manifest(path)
    except ValueError as exc:
        assert "no usable title" in str(exc)
    else:
        raise AssertionError("malformed manifest must fail closed")


def test_required_manifest_is_included_even_outside_scan_prefixes(tmp_path):
    private = tmp_path / "private"
    write_manifest(private / "realrev_source" / "manifest.json", ["first_synthetic"])
    required = private / "other_source" / "materials" / "manifest.json"
    write_manifest(required, ["required_synthetic"])
    out_dir = private / "realrev_output"

    summary = EXC.build_formal_exclusions(private, out_dir, [required])
    excluded = json.loads((out_dir / EXC.EXCLUDED_TITLES_NAME).read_text(encoding="utf-8"))
    assert "Required synthetic" in excluded
    assert summary["source_manifest_count"] == 2

    missing = private / "other_source" / "missing.json"
    try:
        EXC.build_formal_exclusions(private, private / "realrev_output_missing", [missing])
    except ValueError as exc:
        assert "required source manifest is missing" in str(exc)
    else:
        raise AssertionError("missing required manifest must fail closed")
