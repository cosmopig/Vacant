"""Tests for the independent replication-batch 651-title exclusion check."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import replication_exclusion_check as RC  # noqa: E402

EXPECTED_KEYS = {"sets_checked", "title_comparisons", "hits", "excluded_titles_file_sha256"}


def write_passed_set(materials: Path, title: str, set_name: str = "set_01") -> None:
    root = materials / set_name
    root.mkdir(parents=True)
    manifest = {
        "sets": [
            {
                "set": set_name,
                "pages": ["a.html"],
                "revisions": [{"a.html": {"title": title, "revid": 1, "timestamp": "2026-01-01T00:00:00Z"}}],
                "claims": [],
            }
        ]
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "validity.json").write_text(json.dumps({"passed": True}), encoding="utf-8")


def write_exclusions(tmp_path: Path, titles: list[str]) -> Path:
    path = tmp_path / "excluded.json"
    path.write_text(json.dumps(titles, ensure_ascii=False), encoding="utf-8")
    return path


def run_check(tmp_path: Path, title: str, excluded_titles: list[str]) -> tuple[int, dict]:
    materials = tmp_path / "materials"
    write_passed_set(materials, title)
    excluded = write_exclusions(tmp_path, excluded_titles)
    out = tmp_path / "check.json"
    rc = RC.main(["--materials-root", str(materials), "--excluded-titles", str(excluded), "--out", str(out)])
    return rc, json.loads(out.read_text(encoding="utf-8"))


def test_no_hit_returns_zero_and_counts_only(tmp_path):
    rc, payload = run_check(tmp_path, "Alpha Player", ["Other Player"])
    assert rc == 0
    assert set(payload) == EXPECTED_KEYS
    assert payload["sets_checked"] == 1
    assert payload["title_comparisons"] == 1
    assert payload["hits"] == 0
    assert len(payload["excluded_titles_file_sha256"]) == 64


def test_exact_hit_returns_nonzero(tmp_path):
    rc, payload = run_check(tmp_path, "Alpha Player", ["Alpha Player"])
    assert rc != 0
    assert payload["hits"] == 1


def test_normalized_same_title_counts_as_hit(tmp_path):
    rc, payload = run_check(tmp_path, "alpha_player ", ["Alpha player"])
    assert rc != 0
    assert payload["hits"] == 1
