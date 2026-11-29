"""ops/redo/analysis/prompt_answer_leak_check_resolve.py 的單元測試（合成材料）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ops" / "redo" / "analysis" / "prompt_answer_leak_check_resolve.py"


def _load():
    spec = importlib.util.spec_from_file_location("prompt_answer_leak_check_resolve_test", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["prompt_answer_leak_check_resolve_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_manifest(path: pathlib.Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "schema": "synthetic-repair-materials/test",
        "sets": [{
            "set": "set_A99",
            "claims": [{"id": "c01"}],
            "truth": [{"c01": value}],
        }],
    }), encoding="utf-8")


def _write_run_json(run_root: pathlib.Path, material_dir: pathlib.Path, manifest_sha256: str) -> None:
    run_root.mkdir(parents=True, exist_ok=True)
    (run_root / "RUN.json").write_text(json.dumps({
        "schema": "synthetic-run/test",
        "plan_body": {
            "materials": [{
                "dir": str(material_dir),
                "manifest_sha256": manifest_sha256,
                "sets": ["set_A99"],
            }],
        },
    }), encoding="utf-8")


def _write_clean_prompt(run_root: pathlib.Path, text: str = "clean synthetic prompt\n") -> None:
    prompt_dir = run_root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "prompt.txt").write_text(text, encoding="utf-8")


def _sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_resolves_recorded_sha_to_provisional_manifest_dir(tmp_path):
    mod = _load()
    materials_root = tmp_path / "materials"
    final_dir = materials_root / "final"
    prov_dir = materials_root / "final_prov_20261129T141918Z"
    _write_manifest(final_dir / "manifest.json", "new synthetic answer")
    old_value = "old synthetic answer"
    _write_manifest(prov_dir / "manifest.json", old_value)
    old_sha = _sha256(prov_dir / "manifest.json")

    root = tmp_path / "runroot"
    _write_run_json(root, final_dir, old_sha)
    _write_clean_prompt(root, "prompt accidentally contains old synthetic answer\n")

    out = mod.frozen.scan_root("synthetic", root)
    assert out["hits"] == 1
    assert out["pass"] is False
    resolution = out["manifest_resolution"]
    assert resolution == [{
        "material_index": 0,
        "recorded_manifest_sha256": old_sha,
        "resolved_dir": "final_prov_20261129T141918Z",
        "status": "resolved",
        "error": None,
        "identical_manifest_matches": 1,
    }]


def test_missing_recorded_sha_is_material_error_not_a_guess(tmp_path):
    mod = _load()
    materials_root = tmp_path / "materials"
    final_dir = materials_root / "final"
    _write_manifest(final_dir / "manifest.json", "current synthetic answer")
    missing_sha = "0" * 64

    root = tmp_path / "runroot"
    _write_run_json(root, final_dir, missing_sha)
    _write_clean_prompt(root)

    out = mod.frozen.scan_root("synthetic", root)
    assert out["material_errors"] == 1
    assert out["structural_errors"] == 1
    assert out["comparisons"] == 0
    assert out["pass"] is False
    assert out["manifest_resolution"][0]["recorded_manifest_sha256"] == missing_sha
    assert out["manifest_resolution"][0]["status"] == "error"
    assert out["manifest_resolution"][0]["error"] == "no_matching_manifest_sha256"
    assert out["manifest_resolution"][0]["resolved_dir"] is None


def test_cli_output_contains_no_absolute_paths_and_only_dirname(tmp_path):
    materials_root = tmp_path / "materials"
    final_dir = materials_root / "final"
    prov_dir = materials_root / "final_prov_20261129T141918Z"
    _write_manifest(final_dir / "manifest.json", "new synthetic answer")
    _write_manifest(prov_dir / "manifest.json", "old synthetic answer")
    old_sha = _sha256(prov_dir / "manifest.json")

    root = tmp_path / "runroot"
    _write_run_json(root, final_dir, old_sha)
    _write_clean_prompt(root)
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", f"clean={root}", "--out", str(out_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    encoded = out_path.read_text(encoding="utf-8")
    report = json.loads(encoded)
    resolution = report["roots"][0]["manifest_resolution"][0]
    assert resolution["resolved_dir"] == "final_prov_20261129T141918Z"
    assert "/" not in resolution["resolved_dir"]
    assert str(tmp_path) not in encoded
    assert str(final_dir) not in encoded
    assert str(prov_dir) not in encoded
