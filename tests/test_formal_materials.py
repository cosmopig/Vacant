"""Focused tests for the formal per-set materials pipeline and cutoff finalize."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import formal_materials as FM  # noqa: E402

FOOTBALL_HTML = """
<html><body><table class="infobox vcard">
<tr><th colspan="4">Senior career*</th></tr>
<tr><th>Years</th><td>Team</td><td>Apps</td><td>(Gls)</td></tr>
<tr><th>2020–2022</th><td>Example City</td><td>31</td><td>(4)</td></tr>
<tr><th>2021</th><td>→ Loanside Rovers</td><td>9</td><td>(1)</td></tr>
</table></body></html>
"""


def write_fetch_set(fetch: Path, seq: int, title_prefix: str = "Synthetic Player") -> str:
    set_name = f"set_{seq:02d}"
    site = fetch / "sets" / set_name / "cycle_0" / "site"
    site.mkdir(parents=True, exist_ok=True)
    filenames = ["a.html", "b.html", "c.html"]
    revisions = {}
    for i, filename in enumerate(filenames, 1):
        site.joinpath(filename).write_text(FOOTBALL_HTML, encoding="utf-8")
        revisions[filename] = {
            "title": f"{title_prefix} {seq}-{i}",
            "revid": seq * 100 + i,
            "timestamp": "2026-01-01T00:00:00Z",
        }
    resume = fetch / ".resume"
    resume.mkdir(exist_ok=True)
    journal = {
        "written_utc": "2026-11-29T10:00:00Z",
        "entry": {"set": set_name, "pages": filenames, "revisions": [revisions], "claims": []},
    }
    (resume / f"{set_name}.json").write_text(json.dumps(journal), encoding="utf-8")
    return set_name


def exclusion_file(tmp_path: Path, titles: list[str]) -> Path:
    path = tmp_path / "excluded.json"
    path.write_text(json.dumps({"titles": titles}), encoding="utf-8")
    return path


def pin_exclusion_hash(monkeypatch, path: Path) -> None:
    monkeypatch.setattr(FM, "EXCLUDED_TITLES_SHA256_PREFIX", hashlib.sha256(path.read_bytes()).hexdigest())


def test_process_set_pass_reject_and_finalize_order(tmp_path, monkeypatch):
    fetch = tmp_path / "fetch"
    materials = tmp_path / "materials"
    first = write_fetch_set(fetch, 2)
    second = write_fetch_set(fetch, 1)
    excluded = exclusion_file(tmp_path, ["Other Synthetic Title"])
    pin_exclusion_hash(monkeypatch, excluded)

    for set_name in (first, second):
        result = FM.process_set(fetch_root=fetch, materials_root=materials, set_name=set_name, exclusion_path=excluded)
        assert result["passed"] is True
        assert result["checks"]["dataset_shape"]["passed"] is True
        assert result["checks"]["exclusion_zero_overlap"]["passed"] is True
        assert (materials / set_name / "validity.json").is_file()

    final = FM.finalize(fetch_root=fetch, materials_root=materials, cutoff="2026-11-29T18:00:00Z")
    assert final["completion_sequences"] == [1, 2]
    assert final["set_names"] == ["set_01", "set_02"]
    assert final["n_sets"] == 2
    assert len(final["manifest_sha256"]) == 64
    assert (materials / "final" / "sets" / "set_01" / "template.md").is_file()

    rejected_titles = exclusion_file(tmp_path, ["Synthetic Player 1-1"])
    pin_exclusion_hash(monkeypatch, rejected_titles)
    rejected_materials = tmp_path / "rejected_materials"
    bad = FM.process_set(fetch_root=fetch, materials_root=rejected_materials, set_name="set_01", exclusion_path=rejected_titles)
    assert bad["passed"] is False
    assert "exclusion_zero_overlap" in bad["reject_reasons"]
    reject_lines = (rejected_materials / "rejected.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(reject_lines) == 1
    assert json.loads(reject_lines[0])["set"] == "set_01"


def test_finalize_cutoff_excludes_late_or_failed_groups(tmp_path, monkeypatch):
    fetch = tmp_path / "fetch"
    materials = tmp_path / "materials"
    early = write_fetch_set(fetch, 1)
    late = write_fetch_set(fetch, 2)
    excluded = exclusion_file(tmp_path, [])
    pin_exclusion_hash(monkeypatch, excluded)
    for set_name in (early, late):
        result = FM.process_set(fetch_root=fetch, materials_root=materials, set_name=set_name, exclusion_path=excluded)
        assert result["passed"] is True
    late_journal = fetch / ".resume" / f"{late}.json"
    obj = json.loads(late_journal.read_text(encoding="utf-8"))
    obj["written_utc"] = "2026-11-29T18:00:01Z"
    late_journal.write_text(json.dumps(obj), encoding="utf-8")
    final = FM.finalize(fetch_root=fetch, materials_root=materials, cutoff="2026-11-29T18:00:00Z")
    assert final["completion_sequences"] == [1]
    assert final["set_names"] == [early]
