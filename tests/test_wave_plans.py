"""Determinism tests for formal wave splitting and odd/even host assignment."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import make_wave_plans as MW  # noqa: E402


def write_materials(tmp_path: Path, n: int = 12) -> Path:
    materials = tmp_path / "materials"
    materials.mkdir()
    names = [f"set_{i:02d}" for i in range(1, n + 1)]
    manifest = {"schema": "synthetic", "sets": [{"set": name, "claims": []} for name in names]}
    (materials / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    finalize = {
        "completion_sequences": list(range(1, n + 1)),
        "set_names": names,
    }
    (materials / "finalize.json").write_text(json.dumps(finalize, indent=1) + "\n", encoding="utf-8")
    return materials


def test_wave_split_host_parity_and_byte_determinism(tmp_path, monkeypatch):
    materials = write_materials(tmp_path, 12)
    models = tmp_path / "models.json"
    models.write_text('{"synthetic": true}\n', encoding="utf-8")
    monkeypatch.setattr(MW, "MODELS_JSON", models)

    out1 = tmp_path / "plans1"
    out2 = tmp_path / "plans2"
    index1 = MW.generate(materials_dir=materials, out_dir=out1, b_cap=1600000)
    index2 = MW.generate(materials_dir=materials, out_dir=out2, b_cap=1600000)
    assert index1 == index2
    assert (out1 / "index.json").read_bytes() == (out2 / "index.json").read_bytes()

    by_key = {(p["wave"], p["host"]): p for p in index1["plans"]}
    assert by_key[(1, "1003")]["completion_sequences"] == [1, 3, 5, 7, 9]
    assert by_key[(1, "1004")]["completion_sequences"] == [2, 4, 6, 8, 10]
    assert by_key[(2, "1003")]["completion_sequences"] == [11]
    assert by_key[(2, "1004")]["completion_sequences"] == [12]
    assert by_key[(1, "1003")]["root_name"] == "repairformal_w01_q9_1003"
    assert by_key[(2, "1004")]["root_name"] == "repairformal_w02_q9_1004"

    for row in index1["plans"]:
        plan = json.loads((out1 / row["plan_file"]).read_text(encoding="utf-8"))
        assert plan["id"] == row["root_name"]
        assert plan["wave"]["completion_sequences"] == row["completion_sequences"]
        assert plan["token_budget"] == 1600000
        assert plan["scoring"]["score_after_batch_complete"] is True
        assert plan["scoring"]["scorer_version"] == "v2.1"
        assert plan["scoring"]["sensitivity_scorer_version"] == "v2"
        assert plan["providers"][0]["sets"] == row["sets"]


def test_positional_sequence_fallback_for_dry_run_manifest(tmp_path, monkeypatch):
    materials = tmp_path / "materials"
    materials.mkdir()
    manifest = {"sets": [{"set": f"set_{i:02d}", "claims": []} for i in range(1, 4)]}
    (materials / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    models = tmp_path / "models.json"
    models.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(MW, "MODELS_JSON", models)
    index = MW.generate(materials_dir=materials, out_dir=tmp_path / "plans", b_cap=1600000)
    got = {(p["host"], tuple(p["completion_sequences"])) for p in index["plans"]}
    assert ("1003", (1, 3)) in got
    assert ("1004", (2,)) in got
