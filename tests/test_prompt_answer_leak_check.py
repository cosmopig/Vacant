"""ops/redo/analysis/prompt_answer_leak_check.py 的單元測試（合成材料、零模型呼叫）。"""
from __future__ import annotations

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

    out = mod.scan_root("synthetic", root, answers)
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
    rnd = root / "cells" / "set_A99" / "r1" / "L" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("completely clean synthetic prompt\n", encoding="utf-8")
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--materials-manifest", str(manifest), "--root", f"clean={root}", "--out", str(out_path)],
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
    rnd = root / "cells" / "set_A99" / "r1" / "R" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("zzq synthetic appears here\n", encoding="utf-8")
    out_path = tmp_path / "out.json"

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--materials-manifest", str(manifest), "--root", f"hit={root}", "--out", str(out_path)],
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
    answers, _stats = mod.load_answer_values(manifest)
    container = tmp_path / "container"
    rnd = container / "private-run-name" / "cells" / "set_A99" / "r1" / "F" / "round_1" / "run"
    rnd.mkdir(parents=True)
    (rnd / "prompt.txt").write_text("clean nested prompt\n", encoding="utf-8")

    out = mod.scan_root("container", container, answers)
    assert out["run_roots_scanned"] == 1
    assert out["comparisons"] == 3
    assert out["hits"] == 0
    assert out["pass"] is True
    assert "private-run-name" not in json.dumps(out, ensure_ascii=False)


def test_empty_smoke_container_is_not_a_vacuous_pass(tmp_path):
    mod = _load()
    manifest = tmp_path / "manifest.json"
    _write_manifest(manifest)
    answers, _stats = mod.load_answer_values(manifest)
    container = tmp_path / "container"
    (container / "aborted-run" / "cells").mkdir(parents=True)

    out = mod.scan_root("empty", container, answers)
    assert out["run_roots_scanned"] == 1
    assert out["comparisons"] == 0
    assert out["pass"] is False
