#!/usr/bin/env python3
"""Offline self-test for c_baseline_make_shards.py (stdlib only)."""
from __future__ import annotations

import copy
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PLAN_DIR = HERE.parent / "plans"
sys.path.insert(0, str(HERE))
import c_baseline_make_shards as shards  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def load_plan(name: str) -> dict:
    return json.loads((PLAN_DIR / name).read_text(encoding="utf-8"))


def without_shard_delta(plan: dict) -> dict:
    out = copy.deepcopy(plan)
    for key in ("id", "tasks", "execution_shard"):
        out.pop(key, None)
    return out


def check_union(actual: dict[int, list[str]], source_tasks: list[str], shard_count: int) -> None:
    flat = [task for shard in range(shard_count) for task in actual[shard]]
    check(sorted(flat) == sorted(source_tasks), "shard union must equal the original task set")
    check(len(flat) == len(set(flat)), "shards must not duplicate tasks")
    check(set(actual) == set(range(shard_count)), "shard keys must be exactly 0..shard_count-1")


def main() -> int:
    for source_name, r2 in (("c_baseline_g12b_colab.json", False), ("c_baseline_g12b_r2_colab.json", True)):
        source_path = PLAN_DIR / source_name
        source = load_plan(source_name)
        source_tasks = source["tasks"]
        check(len(source_tasks) == 60, f"{source_name} must have 60 tasks")
        check(source_tasks == sorted(source_tasks), f"{source_name} tasks must already be in the fixed sorted order")

        # The pure shard function is deterministic, uses zero-based i mod n, and
        # partitions without loss or duplication.
        three = shards.shard_tasks(source_tasks, 3)
        check(three == shards.shard_tasks(source_tasks, 3), "3-shard split must be deterministic")
        check_union(three, source_tasks, 3)
        check(all(len(three[i]) == 20 for i in range(3)), "each of 3 shards must contain exactly 20 tasks")
        for pos, task in enumerate(sorted(source_tasks)):
            check(task in three[pos % 3], f"task at zero-based position {pos} must be in shard {pos % 3}")

        two = shards.shard_tasks(source_tasks, 2)
        check(two == shards.shard_tasks(source_tasks, 2), "2-shard split must be deterministic")
        check_union(two, source_tasks, 2)
        check(all(len(two[i]) == 30 for i in range(2)), "each of 2 backup shards must contain exactly 30 tasks")
        for pos, task in enumerate(sorted(source_tasks)):
            check(task in two[pos % 2], f"backup task at zero-based position {pos} must be in shard2of{pos % 2}")

        # Input ordering does not affect the sanctioned sorted shard assignment.
        reversed_tasks = list(reversed(sorted(source_tasks)))
        check(shards.shard_tasks(reversed_tasks, 3) == three, "shard function must sort by task id before assigning")

        # Generated files in the repo are exactly the mechanical product of the
        # corresponding unsharded formal plan except for id, tasks, and the
        # per-shard metadata object.
        for count in (3, 2):
            for index in range(count):
                generated = shards.make_shard_plan(source, source_path, count, index)
                token = shards.shard_token(count, index)
                expected_stem = f"c_baseline_g12b{'_r2' if r2 else ''}_{token}_colab"
                check(generated["id"] == expected_stem, f"generated id mismatch for {count}/{index}: {generated['id']}")
                out_path = PLAN_DIR / (expected_stem + ".json")
                check(out_path.is_file(), f"missing generated shard plan {out_path.name}")
                on_disk = json.loads(out_path.read_text(encoding="utf-8"))
                check(on_disk == generated, f"{out_path.name} is not in sync with the mechanical generator")
                check(without_shard_delta(on_disk) == without_shard_delta(source),
                      f"{out_path.name} must differ from its source only in id/tasks/execution_shard")
                meta = on_disk["execution_shard"]
                check(meta["execution_only"] is True and meta["not_an_experimental_condition"] is True,
                      "shard metadata must say execution-only/not an experimental condition")
                check(meta["shard_count"] == count and meta["shard_index"] == index,
                      "shard metadata count/index mismatch")
                check("merge all shards" in meta["analysis_rule"], "analysis rule must require merging shards")

    # Synthetic small case makes the zero-based modulo assignment explicit.
    toy = shards.shard_tasks(["g", "f", "e", "d", "c", "b", "a"], 3)
    check(toy[0] == ["a", "d", "g"], "i mod 3 assignment for shard 0")
    check(toy[1] == ["b", "e"], "i mod 3 assignment for shard 1")
    check(toy[2] == ["c", "f"], "i mod 3 assignment for shard 2")
    toy2 = shards.shard_tasks(["g", "f", "e", "d", "c", "b", "a"], 2)
    check(toy2[0] == ["a", "c", "e", "g"], "i mod 2 assignment for shard2of0")
    check(toy2[1] == ["b", "d", "f"], "i mod 2 assignment for shard2of1")

    # Fail closed on duplicates, non-sanctioned shard counts, and sharded sources.
    dup = copy.deepcopy(load_plan("c_baseline_g12b_colab.json"))
    dup["tasks"][1] = dup["tasks"][0]
    try:
        shards.sorted_tasks(dup)
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate task ids must fail closed")
    try:
        shards.shard_tasks(["a"], 4)
    except ValueError:
        pass
    else:
        raise AssertionError("a non-sanctioned 4-shard layout must fail closed")
    try:
        shards._validate_source_name(pathlib.Path("c_baseline_g12b_shard0_colab.json"))
    except ValueError:
        pass
    else:
        raise AssertionError("a shard plan must not be accepted as a source plan")

    # CLI writes the expected files and is deterministic for a fresh output dir.
    with tempfile.TemporaryDirectory(dir=HERE) as td:
        out_dir = pathlib.Path(td)
        cmd = [
            sys.executable,
            str(HERE / "c_baseline_make_shards.py"),
            str(PLAN_DIR / "c_baseline_g12b_colab.json"),
            "--shards",
            "3",
            "--out-dir",
            str(out_dir),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        check(r.returncode == 0, f"CLI failed: {r.stderr}")
        names = sorted(p.name for p in out_dir.glob("*.json"))
        check(names == [f"c_baseline_g12b_shard{i}_colab.json" for i in range(3)],
              f"CLI wrote unexpected files: {names}")
        first = {p.name: p.read_text(encoding="utf-8") for p in out_dir.glob("*.json")}
        for p in out_dir.glob("*.json"):
            p.unlink()
        r = subprocess.run(cmd, capture_output=True, text=True)
        check(r.returncode == 0, f"second CLI run failed: {r.stderr}")
        second = {p.name: p.read_text(encoding="utf-8") for p in out_dir.glob("*.json")}
        check(first == second, "CLI output must be byte-for-byte deterministic")
        r = subprocess.run([
            sys.executable,
            str(HERE / "c_baseline_make_shards.py"),
            str(PLAN_DIR / "c_baseline_g12b_colab.json"),
            "--shards",
            "4",
            "--out-dir",
            str(out_dir),
        ], capture_output=True, text=True)
        check(r.returncode == 2, "CLI must reject a non-sanctioned shard count")

    print("c_baseline_make_shards self-test: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
