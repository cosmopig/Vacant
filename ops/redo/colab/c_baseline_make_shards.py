#!/usr/bin/env python3
"""Mechanically shard the 12B direction-C baseline plans.

The shard rule fixed on 2026-11-29 is deliberately small:
  * sort task ids lexicographically;
  * count positions from zero;
  * position i belongs to shard ``i mod shard_count``;
  * only the sanctioned 3-shard preferred layout and 2-shard backup layout exist.

A shard is an execution split only. It changes neither the cell definitions nor the
analysis unit; analysis merges all shards and uses the original 60-task plan. This
script is stdlib-only and touches no network, Colab, or VM.
"""
from __future__ import annotations

import argparse
import copy
import json
import pathlib
import sys
from typing import Any

VALID_SHARD_COUNTS = (2, 3)
EXPECTED_TASK_COUNT = 60
SOURCE_PREFIX = "c_baseline_g12b"
SOURCE_SUFFIX = "_colab.json"


def _validate_source_name(source_path: pathlib.Path) -> None:
    name = source_path.name
    if not (name.startswith(SOURCE_PREFIX) and name.endswith(SOURCE_SUFFIX)):
        raise ValueError(f"source plan must be an unsharded c_baseline_g12b*_colab.json file, got {name}")
    if "_shard" in name[: -len(".json")]:
        raise ValueError(f"source plan must be unsharded, got {name}")


def sorted_tasks(plan: dict[str, Any]) -> list[str]:
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or not tasks or any(not isinstance(t, str) or not t for t in tasks):
        raise ValueError("plan tasks must be a non-empty list of task-id strings")
    if len(tasks) != EXPECTED_TASK_COUNT:
        raise ValueError(f"the 12B C-baseline source plan must contain exactly {EXPECTED_TASK_COUNT} tasks, got {len(tasks)}")
    if len(set(tasks)) != len(tasks):
        raise ValueError("plan tasks contain duplicates")
    return sorted(tasks)


def shard_tasks(tasks: list[str], shard_count: int) -> dict[int, list[str]]:
    if shard_count not in VALID_SHARD_COUNTS:
        raise ValueError(f"shard_count must be one of {VALID_SHARD_COUNTS}; no other layout is sanctioned")
    ordered = sorted(tasks)
    return {
        shard_index: [task for pos, task in enumerate(ordered) if pos % shard_count == shard_index]
        for shard_index in range(shard_count)
    }


def shard_token(shard_count: int, shard_index: int) -> str:
    if shard_count == 3:
        return f"shard{shard_index}"
    if shard_count == 2:
        return f"shard2of{shard_index}"
    raise ValueError(f"unsupported shard_count {shard_count}")


def shard_plan_id(source_id: str, shard_count: int, shard_index: int) -> str:
    token = shard_token(shard_count, shard_index)
    suffix = "_colab"
    if source_id.endswith(suffix):
        return source_id[: -len(suffix)] + "_" + token + suffix
    return source_id + "_" + token


def source_plan_label(source_path: pathlib.Path) -> str:
    # Plan metadata is committed to git, so never embed an absolute local path.
    return "ops/redo/plans/" + source_path.name


def make_shard_plan(
    source_plan: dict[str, Any],
    source_path: pathlib.Path,
    shard_count: int,
    shard_index: int,
) -> dict[str, Any]:
    if shard_count not in VALID_SHARD_COUNTS:
        raise ValueError(f"shard_count must be one of {VALID_SHARD_COUNTS}")
    if shard_index < 0 or shard_index >= shard_count:
        raise ValueError(f"shard_index must be in [0,{shard_count})")
    ordered = sorted_tasks(source_plan)
    shards = shard_tasks(ordered, shard_count)
    source_id = source_plan.get("id")
    if not isinstance(source_id, str) or not source_id:
        raise ValueError("source plan must have a non-empty string id")

    out = copy.deepcopy(source_plan)
    out["id"] = shard_plan_id(source_id, shard_count, shard_index)
    out["tasks"] = shards[shard_index]
    out["execution_shard"] = {
        "execution_only": True,
        "not_an_experimental_condition": True,
        "source_plan": source_plan_label(source_path),
        "source_plan_id": source_id,
        "shard_count": shard_count,
        "shard_index": shard_index,
        "shard_token": shard_token(shard_count, shard_index),
        "task_order_rule": "sort task ids lexicographically; zero-based position i goes to shard i mod shard_count",
        "tasks_in_shard": len(shards[shard_index]),
        "same_cell_conditions": "reps, arms, pair, prompt, timeouts, wheel, provider/model, acceptance/grader, and common context C are unchanged",
        "unit_effect": "total experiment units are unchanged; concurrent shards reduce wall-clock time to approximately 1/shard_count",
        "analysis_rule": "do not analyze a shard separately; merge all shards for the model and analyze under the original 60-task plan",
        "vm_readback_consistency_required": [
            "model_id",
            "quantization",
            "max_model_len/common_context_c",
            "kv_cache_tokens",
            "vllm_version",
        ],
        "inconsistent_shard_rule": "invalidate and rerun any shard whose VM readback differs; never impute or merge an inconsistent shard",
    }
    return out


def write_shard_plans(source_path: pathlib.Path, out_dir: pathlib.Path, shard_count: int) -> list[pathlib.Path]:
    _validate_source_name(source_path)
    source_plan = json.loads(source_path.read_text(encoding="utf-8"))
    written = []
    for shard_index in range(shard_count):
        shard_plan = make_shard_plan(source_plan, source_path, shard_count, shard_index)
        out_path = out_dir / (shard_plan["id"] + ".json")
        out_path.write_text(json.dumps(shard_plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        written.append(out_path)
    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("source_plan", type=pathlib.Path, help="unsharded c_baseline_g12b*_colab.json source plan")
    ap.add_argument("--shards", type=int, choices=VALID_SHARD_COUNTS, required=True, help="sanctioned shard count: 3 preferred, 2 backup")
    ap.add_argument("--out-dir", type=pathlib.Path, help="output directory (default: source plan directory)")
    args = ap.parse_args(argv)
    out_dir = args.out_dir or args.source_plan.parent
    try:
        written = write_shard_plans(args.source_plan, out_dir, args.shards)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for path in written:
        print(path.as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
