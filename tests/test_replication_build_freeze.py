"""Tests for replication freeze builder extra repository-file pinning."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "ops" / "redo" / "audit" / "repair_replication_20261130" / "build_freeze.py"
spec = importlib.util.spec_from_file_location("replication_build_freeze_test", SCRIPT)
assert spec and spec.loader
BF = importlib.util.module_from_spec(spec)
sys.modules["replication_build_freeze_test"] = BF
spec.loader.exec_module(BF)


def make_repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for rel in BF.REPO_FILES:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"placeholder {rel}\n", encoding="utf-8")
    return root


def write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}\n", encoding="utf-8")
    exclusion = tmp_path / "exclusion.summary.json"
    exclusion.write_text(json.dumps({"excluded_count": 651, "excluded_titles_sha256": "x"}) + "\n", encoding="utf-8")
    readback = tmp_path / "readback.json"
    readback.write_text(json.dumps({"hosts": {h: dict(BF.EXPECTED_MODEL_READBACK) for h in BF.EXPECTED_HOSTS}}) + "\n", encoding="utf-8")
    return manifest, exclusion, readback


def run_builder(tmp_path: Path, monkeypatch, extra: list[Path] | None = None) -> tuple[int, Path]:
    root = make_repo(tmp_path)
    monkeypatch.setattr(BF, "REPO_ROOT", root)
    manifest, exclusion, readback = write_inputs(tmp_path)
    out = tmp_path / "freeze.json"
    argv = [
        "--materials-manifest", str(manifest),
        "--exclusion-summary", str(exclusion),
        "--model-readback", str(readback),
        "--frozen-utc", "2026-11-30T00:00:00Z",
        "--output", str(out),
    ]
    for path in extra or []:
        argv.extend(["--extra-repo-file", str(path)])
    return BF.main(argv), out


def test_extra_repo_file_is_listed_with_sha256(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    extra = root / "ops/redo/audit/repair_replication_20261130/exclusion_check_test.json"
    extra.parent.mkdir(parents=True, exist_ok=True)
    extra.write_text('{"sets_checked":0}\n', encoding="utf-8")
    # make_repo has already populated the same tree; this call rewrites placeholders harmlessly.
    rc, out = run_builder(tmp_path, monkeypatch, [extra])
    assert rc == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    rel = "ops/redo/audit/repair_replication_20261130/exclusion_check_test.json"
    assert doc["files"][rel] == hashlib.sha256(extra.read_bytes()).hexdigest()


def test_extra_file_outside_repo_is_rejected(tmp_path, monkeypatch, capsys):
    outside = tmp_path / "outside.json"
    outside.write_text("{}\n", encoding="utf-8")
    rc, out = run_builder(tmp_path, monkeypatch, [outside])
    assert rc == 2
    assert not out.exists()
    assert "outside the repository" in capsys.readouterr().err
    assert str(outside) not in capsys.readouterr().err
