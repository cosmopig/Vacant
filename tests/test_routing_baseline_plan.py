"""Synthetic tests for the routing-baseline plan generator (no model calls, no private data)."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo import routing_baseline_plan as RP  # noqa: E402

SHAS = {"scorer": "a" * 64, "rules": "b" * 64, "analysis": "c" * 64}


def template() -> dict:
    return json.loads(RP.TEMPLATE_PLAN.read_text(encoding="utf-8"))


def make_materials(tmp_path: Path, n: int = 40, *, shuffle: bool = True) -> Path:
    names = [f"set_R{i:02d}" for i in range(1, n + 1)]
    seqs = list(range(1, n + 1))
    if shuffle:
        seqs = seqs[::-1]  # manifest order differs from completion order
    d = tmp_path / "materials"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"sets": [{"set": s, "claims": []} for s in names]}), encoding="utf-8")
    (d / "finalize.json").write_text(json.dumps({"set_names": names, "completion_sequences": seqs}), encoding="utf-8")
    return d


def make_lock(ctx: int = 262144) -> dict:
    return {"context_length": ctx, "parallel": 2, "models": {
        t: {"model_id": f"synthetic/{t}", "model_file_sha256": "d" * 64, "quantization": "Q4_SYN", "thinking": "off",
            "hosts": {h: {"loaded_context_length": ctx, "models_loaded_count": 1, "parallel": 2} for h in RP.HOST_ORDER}}
        for t in RP.MODEL_TAGS}}


def build(tmp_path: Path, **kw):
    mat = kw.pop("materials", None) or make_materials(tmp_path)
    return RP.build(materials_dir=mat, materials_dir_label="${D2_PRIVATE}/syn", n_frozen=kw.pop("n", 40),
                    template=template(), lock=kw.pop("lock", None), shas=SHAS)


def test_parity_host_binding_and_order(tmp_path):
    files = build(tmp_path)
    assert sorted(files) == sorted(["index.json"] + [f"routebase_{t}_{h}.json" for t in RP.MODEL_TAGS for h in RP.HOST_ORDER])
    index = json.loads(files["index.json"])
    for host in RP.HOST_ORDER:
        steps = [s for s in index["execution_order"] if s["host"] == host]
        assert [s["kind"] for s in steps] == ["run_model", "switch_measure", "run_model", "switch_measure", "run_model"]
        assert [s.get("model_tag") for s in steps if s["kind"] == "run_model"] == ["m09", "m12", "m27"]
        assert [s["step"] for s in steps] == [1, 2, 3, 4, 5]
        seqs = {tuple(s["completion_sequences"]) for s in steps if s["kind"] == "run_model"}
        assert len(seqs) == 1  # same groups for all three models on a host
        (only,) = seqs
        assert all((q % 2 == 1) == (host == "1003") for q in only) and list(only) == sorted(only)
    plan = json.loads(files["routebase_m27_1004.json"])
    assert plan["arms"] == ["A"] and plan["reps"] == 2
    # set_R01 has completion sequence 40 (even) -> 1004, ordered last
    assert plan["providers"][0]["sets"][-1] == "set_R01"
    assert plan["providers"][0]["name"].endswith("1004")
    assert plan["scoring"]["score_after_batch_complete"] is True


def test_byte_stable(tmp_path):
    a = build(tmp_path)
    b = RP.build(materials_dir=tmp_path / "materials", materials_dir_label="${D2_PRIVATE}/syn", n_frozen=40,
                 template=template(), lock=None, shas=SHAS)
    assert a == b


def test_placeholders_without_lock_and_filled_with_lock(tmp_path):
    files = build(tmp_path)
    p = json.loads(files["routebase_m12_1003.json"])
    assert p["providers"][0]["model"].startswith("<LOCK_AT_LAUNCH:")
    locked = RP.build(materials_dir=tmp_path / "materials", materials_dir_label="x", n_frozen=40,
                      template=template(), lock=make_lock(131072), shas=SHAS)
    q = json.loads(locked["routebase_m12_1003.json"])
    assert q["providers"][0]["model"] == "synthetic/m12" and q["providers"][0]["ctx"] == 131072
    assert json.loads(locked["index.json"])["common_context_length"] == 131072


@pytest.mark.parametrize("mutate", [
    lambda lk: lk["models"]["m27"]["hosts"]["1004"].update(loaded_context_length=65536),
    lambda lk: lk["models"]["m12"]["hosts"]["1003"].update(models_loaded_count=2),
    lambda lk: lk["models"]["m27"]["hosts"]["1003"].update(parallel=1),
    lambda lk: lk["models"]["m09"].update(quantization=None),
    lambda lk: lk["models"].pop("m12"),
])
def test_lock_validation_fail_closed(tmp_path, mutate):
    lk = copy.deepcopy(make_lock())
    mutate(lk)
    with pytest.raises(ValueError):
        build(tmp_path, lock=lk)


def test_n_rules(tmp_path):
    with pytest.raises(ValueError):
        build(tmp_path, materials=make_materials(tmp_path, 39), n=39)


def test_n_mismatch(tmp_path):
    with pytest.raises(ValueError):
        build(tmp_path, n=41)


def test_sequence_errors(tmp_path):
    mat = make_materials(tmp_path)
    fin = json.loads((mat / "finalize.json").read_text())
    fin["completion_sequences"][0] = fin["completion_sequences"][1]
    (mat / "finalize.json").write_text(json.dumps(fin))
    with pytest.raises(ValueError):
        build(tmp_path, materials=mat)
    (mat / "finalize.json").unlink()
    with pytest.raises(ValueError):
        build(tmp_path, materials=mat)


def test_sequence_gaps_allowed(tmp_path):
    mat = make_materials(tmp_path)
    fin = json.loads((mat / "finalize.json").read_text())
    fin["completion_sequences"] = [q + (5 if q > 10 else 0) for q in fin["completion_sequences"]]
    (mat / "finalize.json").write_text(json.dumps(fin))
    index = json.loads(build(tmp_path, materials=mat)["index.json"])
    seqs = [q for s in index["execution_order"] if s.get("model_tag") == "m09" for q in s["completion_sequences"]]
    assert sorted(seqs) == sorted(fin["completion_sequences"])


def test_single_parity_rejected(tmp_path):
    mat = make_materials(tmp_path)
    fin = json.loads((mat / "finalize.json").read_text())
    fin["completion_sequences"] = [2 * q for q in fin["completion_sequences"]]
    (mat / "finalize.json").write_text(json.dumps(fin))
    with pytest.raises(ValueError, match="both hosts"):
        build(tmp_path, materials=mat)


def test_main_writes_files(tmp_path):
    mat = make_materials(tmp_path)
    out = tmp_path / "out"
    assert RP.main(["--materials-dir", str(mat), "--n-frozen", "40", "--out-dir", str(out)]) == 0
    assert (out / "index.json").is_file()
    text = "".join(p.read_text(encoding="utf-8") for p in out.iterdir())
    assert str(tmp_path) not in text
