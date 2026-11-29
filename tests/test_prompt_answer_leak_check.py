"""ops/redo/analysis/prompt_answer_leak_check.py 的單元測試（合成材料、零模型呼叫）。"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ops" / "redo" / "analysis" / "prompt_answer_leak_check.py"


def _load():
    spec = importlib.util.spec_from_file_location("prompt_answer_leak_check", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["prompt_answer_leak_check"] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_manifest(path: pathlib.Path) -> dict[str, str]:
    values = {
        "c01": "909090 (808080)",
        "c02": "zzq synthetic",
        "c03": "2049",
    }
    path.write_text(json.dumps({
        "schema": "synthetic-repair-materials/test",
        "sets": [{
            "set": "set_A99",
            "claims": [{"id": cid} for cid in sorted(values)],
            "truth": [values],
        }],
    }), encoding="utf-8")
    return values


def _write_run_json(run_root: pathlib.Path, manifest: pathlib.Path) -> None:
    run_root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    (run_root / "RUN.json").write_text(json.dumps({
        "schema": "synthetic-run/test",
        "plan_body": {
            "materials": [{
                "dir": str(manifest.parent),
                "manifest_sha256": digest,
                "sets": ["set_A99"],
            }],
        },
    }), encoding="utf-8")


def test_canon_normalizes_surface_only():
    mod = _load()
    assert mod.canon("  `ZZq\u2003 synthetic`  ") == "zzq synthetic"
    assert mod.canon("A\u2212B") == "a-b"
    assert mod.canon("909090   (808080)") == "909090 (808080)"


def test_scan_counts_hits_dedupes_identical_prompts_and_hides_values(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    values = _write_manifest(manifest)
    answers, stats = mod.load_answer_values(manifest)
    assert stats["answer_values"] == 3

    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    hit_round = root / "cells" / "set_A99" / "r1" / "F" / "round_1"
    (hit_round / "run").mkdir(parents=True)
    hit_prompt = "prefix\n909090   (808080)\nsuffix\n"
    (hit_round / "prompt.txt").write_text(hit_prompt, encoding="utf-8")
    (hit_round / "run" / "prompt.txt").write_text(hit_prompt, encoding="utf-8")

    clean_round = root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    clean_round.mkdir(parents=True)
    (clean_round / "prompt.txt").write_text("no answer material here\n", encoding="utf-8")

    missing_round = root / "cells" / "set_A99" / "r1" / "R" / "round_1"
    missing_round.mkdir(parents=True)

    out = mod.scan_root("synthetic", root)
    assert out["prompt_files"] == 3
    assert out["unique_prompt_artifacts"] == 2
    assert out["comparisons"] == 6
    assert out["hits"] == 1
    assert out["hit_prompt_artifacts"] == 1
    assert out["rounds_missing_prompt"] == 1
    assert out["pass"] is False
    encoded = json.dumps(out, ensure_ascii=False)
    for value in values.values():
        assert value not in encoded
        assert mod.canon(value) not in encoded


def test_clean_scan_passes_and_cli_writes_value_free_json(tmp_path):
    manifest = tmp_path / "manifest.json"
    values = _write_manifest(manifest)
    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    rnd = root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("completely clean synthetic prompt\n", encoding="utf-8")
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", f"clean={root}", "--out", str(out_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(out_path.read_text(encoding="utf-8"))
    assert report["pass"] is True
    assert report["totals"]["comparisons"] == 3
    assert report["totals"]["hits"] == 0
    encoded = out_path.read_text(encoding="utf-8")
    for value in values.values():
        assert value not in encoded


def test_cli_reports_hits_as_failure_but_still_writes_output(tmp_path):
    manifest = tmp_path / "manifest.json"
    _write_manifest(manifest)
    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    rnd = root / "cells" / "set_A99" / "r1" / "R" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("zzq synthetic appears here\n", encoding="utf-8")
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--root", f"hit={root}", "--out", str(out_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 1
    report = json.loads(out_path.read_text(encoding="utf-8"))
    assert report["pass"] is False
    assert report["totals"]["hits"] == 1
    assert "zzq synthetic" not in out_path.read_text(encoding="utf-8")


def test_smoke_container_scans_immediate_run_roots_without_exporting_names(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    _write_manifest(manifest)
    container = tmp_path / "container"
    _write_run_json(container / "private-run-name", manifest)
    rnd = container / "private-run-name" / "cells" / "set_A99" / "r1" / "F" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("clean nested prompt\n", encoding="utf-8")

    out = mod.scan_root("container", container)
    assert out["run_roots_scanned"] == 1
    assert out["comparisons"] == 3
    assert out["hits"] == 0
    assert out["pass"] is True
    assert "private-run-name" not in json.dumps(out, ensure_ascii=False)


def test_empty_smoke_container_is_not_a_vacuous_pass(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    _write_manifest(manifest)
    container = tmp_path / "container"
    _write_run_json(container / "aborted-run", manifest)
    (container / "aborted-run" / "cells").mkdir(parents=True)

    out = mod.scan_root("empty", container)
    assert out["run_roots_scanned"] == 1
    assert out["comparisons"] == 0
    assert out["pass"] is False


def test_mask_ignores_agent_current_value_but_reports_raw_hit(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    values = _write_manifest(manifest)
    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    rnd = root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    rnd.mkdir(parents=True)
    prompt = (
        "- report.md line 7 [c01] (synthetic label): current value = " + values["c01"] + ".\n"
        "  Field specification: ordered integer pair; both integers are required.\n"
    )
    (rnd / "prompt.txt").write_text(prompt, encoding="utf-8")

    out = mod.scan_root("synthetic", root)
    assert out["raw_hits"] == 1
    assert out["hits"] == 0
    assert out["pass"] is True


def test_mask_ignores_provided_evidence_snippet_but_reports_raw_hit(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    values = _write_manifest(manifest)
    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    rnd = root / "cells" / "set_A99" / "r1" / "F" / "round_1" / "run"
    rnd.mkdir(parents=True)
    prompt = (
        "Field specifications and located evidence snippets from the source pages:\n"
        "- [c01] synthetic label\n"
        "  Field specification: ordered integer pair; both integers are required.\n"
        "  Evidence snippet (label, http://sources.example/page.html): before " + values["c01"] + " after\n"
    )
    (rnd / "prompt.txt").write_text(prompt, encoding="utf-8")

    out = mod.scan_root("synthetic", root)
    assert out["raw_hits"] == 1
    assert out["hits"] == 0
    assert out["pass"] is True


def test_answer_in_field_spec_or_explanatory_text_still_counts_after_masking(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    values = _write_manifest(manifest)
    root = tmp_path / "runroot"
    _write_run_json(root, manifest)
    rnd = root / "cells" / "set_A99" / "r1" / "R" / "round_1" / "run"
    rnd.mkdir(parents=True)
    prompt = (
        "Explanatory instruction must remain checked: " + values["c02"] + "\n"
        "- report.md line 7 [c01] (synthetic label): current value = synthetic-redacted.\n"
        "  Field specification: write exactly " + values["c01"] + " here.\n"
        "  Evidence snippet (label, http://sources.example/page.html): " + values["c03"] + "\n"
    )
    (rnd / "prompt.txt").write_text(prompt, encoding="utf-8")

    out = mod.scan_root("synthetic", root)
    assert out["raw_hits"] == 3
    assert out["hits"] == 2
    assert out["pass"] is False


def test_manifest_is_resolved_per_run_root_not_one_shared_manifest(tmp_path):
    mod = _load()
    manifest_a = tmp_path / "mat-a" / "manifest.json"
    manifest_b = tmp_path / "mat-b" / "manifest.json"
    manifest_a.parent.mkdir()
    manifest_b.parent.mkdir()
    values_a = _write_manifest(manifest_a)
    manifest_b.write_text(json.dumps({
        "schema": "synthetic-repair-materials/test",
        "sets": [{
            "set": "set_A99",
            "claims": [{"id": "c01"}],
            "truth": [{"c01": "different synthetic answer"}],
        }],
    }), encoding="utf-8")
    root = tmp_path / "runroot"
    _write_run_json(root, manifest_b)
    rnd = root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text(values_a["c01"] + "\n", encoding="utf-8")

    out = mod.scan_root("synthetic", root)
    assert out["materials"][0]["manifest_sha256"] == hashlib.sha256(manifest_b.read_bytes()).hexdigest()
    assert out["raw_hits"] == 0
    assert out["hits"] == 0
    assert out["pass"] is True
