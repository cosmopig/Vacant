"""Tests for the second-model outer wrapper around frozen wave-plan generation."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials import make_wave_plans_second_model as SM  # noqa: E402


def write_materials(tmp_path: Path, n: int = 4) -> Path:
    materials = tmp_path / "materials"
    materials.mkdir()
    names = [f"set_{i:02d}" for i in range(1, n + 1)]
    manifest = {"schema": "synthetic", "sets": [{"set": name, "claims": []} for name in names]}
    (materials / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    (materials / "finalize.json").write_text(
        json.dumps({"completion_sequences": list(range(1, n + 1)), "set_names": names}) + "\n",
        encoding="utf-8",
    )
    return materials


def test_wrapper_rewrites_model_metadata_and_recomputes_plan_shas(tmp_path: Path) -> None:
    materials = write_materials(tmp_path)
    models = tmp_path / "models.json"
    models.write_text('{"synthetic": true}\n', encoding="utf-8")
    out = tmp_path / "plans"
    index = SM.generate_second_model(
        materials_dir=materials,
        out_dir=out,
        b_cap=1600000,
        models_json=models,
        model_id="example/model-a",
        model_name="model-a",
        ctx=131072,
        provider_suffix="xa",
        agentcfg_dir="${D2_PRIVATE}/agentcfg-example",
    )
    assert index["plans"]
    models_sha = hashlib.sha256(models.read_bytes()).hexdigest()
    for row in index["plans"]:
        plan_path = out / row["plan_file"]
        assert hashlib.sha256(plan_path.read_bytes()).hexdigest() == row["plan_sha256"]
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        host = row["host"]
        assert row["root_name"].endswith(f"_q9_{host}")
        assert plan["providers"][0]["name"] == f"lms{host}"
        assert plan["providers"][0]["provider"] == f"lms{host}xa"
        assert plan["providers"][0]["model"] == "example/model-a"
        assert plan["providers"][0]["ctx"] == 131072
        assert plan["providers"][0]["parallel"] == 2
        assert plan["agentcfg"]["dir"] == "${D2_PRIVATE}/agentcfg-example"
        assert plan["agentcfg"]["models_json_sha256"] == models_sha
        assert "install_json" not in plan["agentcfg"]
        assert plan["second_model"]["model"] == "example/model-a"
        assert plan["token_budget"] == 1600000
        assert plan["scoring"]["scorer_version"] == "v2.1"


def test_wrapper_is_byte_deterministic(tmp_path: Path) -> None:
    materials = write_materials(tmp_path)
    models = tmp_path / "models.json"
    models.write_text("{}\n", encoding="utf-8")
    kwargs = dict(
        materials_dir=materials,
        b_cap=1600000,
        models_json=models,
        model_id="example/model-a",
        model_name="model-a",
        ctx=131072,
        provider_suffix="xa",
        agentcfg_dir="${D2_PRIVATE}/agentcfg-example",
    )
    out1 = tmp_path / "plans1"
    out2 = tmp_path / "plans2"
    index1 = SM.generate_second_model(out_dir=out1, **kwargs)
    index2 = SM.generate_second_model(out_dir=out2, **kwargs)
    assert index1 == index2
    assert (out1 / "index.json").read_bytes() == (out2 / "index.json").read_bytes()
