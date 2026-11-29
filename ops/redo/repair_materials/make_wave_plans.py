"""Deterministic formal-batch wave plan generator.

The generator only writes plan JSON/README/index files.  It never launches a
runner.  Assignment is mechanical: completion sequence odd -> host 1003,
even -> host 1004; waves contain sequences 10(k-1)+1..10k.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
from typing import Any

TEMPLATE_PLAN = Path("ops/d2/plans/repair_pilot_run2c_qwen9b.json")
SCORER_PATH = Path("ops/redo/repair_materials/scorer_v2.py")
RULES_PATH = Path("ops/redo/review/SCORER_V2_RULES_20261129.md")
MODELS_JSON = Path("~/dev/ops/agentcfg/repairpilot262k_e273/models.json")
WAVE_SIZE = 10
HOSTS = {True: "1003", False: "1004"}  # key is odd completion sequence


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: Any) -> str:
    data = (json.dumps(payload, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def load_sequence_map(materials_dir: Path, manifest: dict[str, Any]) -> dict[str, int]:
    names = [str(s["set"]) for s in manifest.get("sets") or []]
    finalize_path = materials_dir / "finalize.json"
    if finalize_path.is_file():
        fin = json.loads(finalize_path.read_text(encoding="utf-8"))
        seqs = [int(x) for x in fin.get("completion_sequences") or []]
        fin_names = [str(x) for x in fin.get("set_names") or []]
        if len(seqs) == len(names) and fin_names == names:
            return dict(zip(names, seqs))
    # Dry-run inputs such as run2c have no finalize.json: positional order is the sequence.
    return {name: i + 1 for i, name in enumerate(names)}


def assignments(manifest: dict[str, Any], seqmap: dict[str, int]) -> dict[tuple[int, str], list[dict[str, Any]]]:
    out: dict[tuple[int, str], list[dict[str, Any]]] = {}
    for entry in manifest.get("sets") or []:
        name = str(entry["set"])
        seq = int(seqmap[name])
        wave = (seq - 1) // WAVE_SIZE + 1
        host = HOSTS[bool(seq % 2)]
        out.setdefault((wave, host), []).append({"set": name, "sequence": seq})
    for rows in out.values():
        rows.sort(key=lambda x: x["sequence"])
    return dict(sorted(out.items()))


def make_plan(
    *,
    template: dict[str, Any],
    materials_dir: Path,
    manifest_sha: str,
    wave: int,
    host: str,
    rows: list[dict[str, Any]],
    b_cap: int,
    scorer_sha: str,
    rules_sha: str,
    models_sha: str,
) -> dict[str, Any]:
    plan = copy.deepcopy(template)
    root_name = f"repairformal_w{wave:02d}_q9_{host}"
    set_names = [r["set"] for r in rows]
    provider_src = next(p for p in template["providers"] if str(p.get("name", "")).endswith(host) or str(p.get("provider", "")).endswith(host + "q9"))
    provider = copy.deepcopy(provider_src)
    provider["sets"] = set_names
    provider["ctx"] = 262144
    plan["id"] = f"repairformal_w{wave:02d}_q9_{host}"
    plan["status"] = "DRAFT — DO NOT LAUNCH (formal wave plan generated mechanically; freeze/sign-off required)"
    plan["purpose"] = (
        "DRAFT formal local-repair wave. Arms A/S(TB)/L/R/F; two shared initial drafts per set; "
        "host assignment is completion-sequence parity only. This file does not authorize launch."
    )
    plan["providers"] = [provider]
    plan["materials"] = [{"dir": str(materials_dir), "manifest_sha256": manifest_sha, "sets": set_names}]
    plan["agentcfg"] = {
        "dir": "~/dev/ops/agentcfg/repairpilot262k_e273",
        "copy": ["models.json"],
        "models_json_sha256": models_sha,
        "note": "formal fixed 262144-context e273 configuration; directory is read-only and supplies models.json only",
    }
    plan["alignment"] = {
        "loaded_context_length": 262144,
        "agentcfg_models_json": "~/dev/ops/agentcfg/repairpilot262k_e273/models.json",
        "agentcfg_models_json_sha256": models_sha,
        "decision": "formal waves use the fixed 262144 e273 agent configuration; host pairing remains descriptive and host-bound",
    }
    plan["token_budget"] = int(b_cap)
    plan["token_budget_note"] = (
        "Formal fixed per-cell equal-budget ceiling B_cap from ops/redo/audit/repair_formal_20261129/b_cap.json; "
        "round-boundary cutoff with overshoot recorded."
    )
    plan["runner_memory_max"] = "4G"
    plan["wave"] = {
        "wave": wave,
        "host": host,
        "root_name": root_name,
        "completion_sequences": [r["sequence"] for r in rows],
        "assignment_rule": "completion sequence odd -> 1003, even -> 1004; wave k contains sequences 10(k-1)+1..10k",
    }
    plan["roots"] = f"one root for this host wave: {root_name} (pass with the runner root option; do not share roots concurrently)"
    plan["scoring"] = {
        "scorer_version": "v2.1",
        "sensitivity_scorer_version": "v2",
        "scorer": "ops/redo/repair_materials/scorer_v2.py",
        "scorer_sha256": scorer_sha,
        "rules": "ops/redo/review/SCORER_V2_RULES_20261129.md",
        "rules_sha256": rules_sha,
        "score_after_batch_complete": True,
        "note": "No formal output is scored before the full batch has completed; v2.1 is primary and v2 is the parallel sensitivity scorer.",
    }
    plan.setdefault("prereg", {})["scorer_version"] = "v2.1"
    plan["prereg"]["sensitivity_scorer_version"] = "v2"
    plan["prereg"]["score_after_batch_complete"] = True
    return plan


def generate(
    *,
    materials_dir: Path,
    out_dir: Path,
    b_cap: int,
    template_path: Path = TEMPLATE_PLAN,
) -> dict[str, Any]:
    materials_dir = Path(materials_dir)
    out_dir = Path(out_dir)
    manifest_path = materials_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sha = sha256_file(manifest_path)
    template = json.loads(Path(template_path).read_text(encoding="utf-8"))
    models_path = Path(MODELS_JSON).expanduser()
    if not models_path.is_file():
        raise FileNotFoundError("fixed e273 models.json not found")
    models_sha = sha256_file(models_path)
    scorer_sha = sha256_file(SCORER_PATH)
    rules_sha = sha256_file(RULES_PATH)
    seqmap = load_sequence_map(materials_dir, manifest)
    groups = assignments(manifest, seqmap)
    index_rows = []
    for (wave, host), rows in groups.items():
        root_name = f"repairformal_w{wave:02d}_q9_{host}"
        plan = make_plan(
            template=template,
            materials_dir=materials_dir,
            manifest_sha=manifest_sha,
            wave=wave,
            host=host,
            rows=rows,
            b_cap=b_cap,
            scorer_sha=scorer_sha,
            rules_sha=rules_sha,
            models_sha=models_sha,
        )
        filename = f"{root_name}.json"
        sha = write_json(out_dir / filename, plan)
        index_rows.append({
            "wave": wave,
            "host": host,
            "root_name": root_name,
            "plan_file": filename,
            "plan_sha256": sha,
            "sets": [r["set"] for r in rows],
            "completion_sequences": [r["sequence"] for r in rows],
        })
    index = {
        "schema": "vacant.repair.formal_wave_plans/1",
        "wave_size": WAVE_SIZE,
        "assignment_rule": "completion sequence odd -> host 1003; even -> host 1004",
        "b_cap": int(b_cap),
        "plans": index_rows,
    }
    write_json(out_dir / "index.json", index)
    readme = f"""# Formal wave plan generation rules

These files are generated deterministically; they are drafts and do not authorize launch.

- Input order is the final materials list ordered by fetch completion sequence.
- Wave `k` contains completion sequences `10(k-1)+1..10k` (at most {WAVE_SIZE} groups).
- Within the global completion sequence, odd sequence numbers are assigned to host `1003`; even sequence numbers to host `1004`. Content is never inspected for assignment.
- Each wave/host has exactly one root named `repairformal_w{{k:02d}}_q9_{{host}}` and one plan JSON of the same name.
- Arms are `A/S(TB)/L/R/F`; each group has two shared initial drafts (`reps = 2`).
- The fixed model configuration is `~/dev/ops/agentcfg/repairpilot262k_e273/models.json` with sha256 `{models_sha}`.
- Runner memory policy recorded in each plan: `runner_memory_max = 4G`.
- `B_cap` is `{int(b_cap)}` total tokens under the cache-inclusive `used_tokens_total` definition.
- Scoring is frozen as v2.1 primary and v2 sensitivity, but no formal output may be scored before the full batch completes.
"""
    (out_dir / "README.md").write_text(readme, encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--materials-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--b-cap", type=int, required=True)
    ap.add_argument("--template", type=Path, default=TEMPLATE_PLAN)
    args = ap.parse_args(argv)
    index = generate(materials_dir=args.materials_dir, out_dir=args.out_dir, b_cap=args.b_cap, template_path=args.template)
    print(json.dumps(index, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
