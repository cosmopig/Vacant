#!/usr/bin/env python3
"""Study 2 summaries; peek primary McNemar only when --complete (450 answerable arm-rows)."""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
from vacant_network.research import mcnemar_exact

PRIMARY_ARMS = ("MAJ3", "SELF_REFINE", "VACANT")
N_TASKS_TARGET = 150
EXPECTED_ROWS = N_TASKS_TARGET * len(PRIMARY_ARMS)  # 450


def bank_task_order(bank: dict) -> list[str]:
    return list(bank["split"]["holdout_answerable_ids"])


def complete_triplet_tasks(rows: list[dict], task_order: list[str]) -> tuple[list[str], list[dict]]:
    """Tasks with all primary arms present; fixed bank order for reporting."""
    by_task: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        if r["task_id"] in task_order and r["arm"] in PRIMARY_ARMS:
            by_task[r["task_id"]][r["arm"]] = r
    complete_ids = [tid for tid in task_order if all(a in by_task.get(tid, {}) for a in PRIMARY_ARMS)]
    flat: list[dict] = []
    for tid in complete_ids:
        for a in PRIMARY_ARMS:
            flat.append(by_task[tid][a])
    return complete_ids, flat


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return ((c - m) / d, (c + m) / d)


def mcnemar_paired(vac_rows: list[dict], succ_a: Callable[[dict], bool], succ_b: Callable[[dict], bool]) -> dict:
    bb = cc = 0
    for r in vac_rows:
        a_ok, b_ok = succ_a(r), succ_b(r)
        if not a_ok and b_ok:
            bb += 1
        if a_ok and not b_ok:
            cc += 1
    return {"b": bb, "c": cc, "p": mcnemar_exact(bb, cc), "n_paired": len(vac_rows)}


def mcnemar_arms(rows: list[dict], arm_a: str, arm_b: str, *, task_ids: list[str] | None = None) -> dict:
    by: dict[str, dict[str, bool]] = defaultdict(dict)
    for r in rows:
        by[r["task_id"]][r["arm"]] = bool(r.get("oracle_whole_success"))
    order = task_ids or sorted(by)
    bb = cc = 0
    n_paired = 0
    for tid in order:
        arms = by.get(tid, {})
        if arm_a not in arms or arm_b not in arms:
            continue
        n_paired += 1
        if not arms[arm_a] and arms[arm_b]:
            bb += 1
        if arms[arm_a] and not arms[arm_b]:
            cc += 1
    return {
        "arm_a": arm_a,
        "arm_b": arm_b,
        "b": bb,
        "c": cc,
        "p": mcnemar_exact(bb, cc),
        "n_paired": n_paired,
    }


def one_greedy_gate_success(r: dict) -> bool:
    """ONE proxy from VACANT rows: greedy draft correct without repair."""
    return bool(r.get("draft_oracle_success")) and not bool(r.get("repair_fired"))


def utility_grid(rows: list[dict], arm: str) -> dict:
    rs = [r for r in rows if r["arm"] == arm]
    if not rs:
        return {}
    out = {}
    for lam in (1, 3, 10):
        for cpen in (0, 0.5):
            u = 0.0
            for r in rs:
                shipped = r.get("shipped")
                if not shipped:
                    u -= cpen
                    continue
                rel = 1.0 if r.get("oracle_whole_success") else 0.0
                u += rel - lam * (1.0 - rel) - cpen
            out[f"lambda_{lam}_c_{cpen}"] = u / len(rs)
    return out


def vacant_mechanism(vac: list[dict]) -> dict:
    n = len(vac)
    act = [r for r in vac if r.get("repair_fired")]
    r2w = [r for r in vac if r.get("draft_oracle_success") and not r.get("oracle_whole_success")]
    gains = []
    for r in act:
        gains.append(int(bool(r.get("oracle_whole_success"))) - int(bool(r.get("draft_oracle_success"))))
    trunc = sum(1 for r in act if r.get("final") == {})
    return {
        "n": n,
        "repair_activation_rate": len(act) / n if n else 0,
        "right_to_wrong_regressions": len(r2w),
        "conditional_repair_gain_mean": sum(gains) / len(gains) if gains else None,
        "net_repair_improved": sum(1 for g in gains if g > 0),
        "truncation_proxy_empty_final": trunc,
        "one_greedy_gate_success_rate": sum(1 for r in vac if one_greedy_gate_success(r)) / n if n else 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--bank", type=Path, default=Path(__file__).parent / "data" / "tasks_study2.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument(
        "--finalize",
        action="store_true",
        help="Run McNemar on complete triplets (post-stop analysis only)",
    )
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text(encoding="utf-8"))
    task_order = bank_task_order(bank)
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    answerable = [
        r for r in rows
        if r["task_id"] in task_order
    ]
    complete_ids, primary_rows = complete_triplet_tasks(answerable, task_order)
    n_tasks = len(complete_ids)
    summary: dict = {
        "stopping_rule": "PREREG_STOPPING_20261129.md",
        "n_rows_total": len(rows),
        "n_answerable_arm_rows_raw": len(answerable),
        "n_tasks_complete_triplets": n_tasks,
        "n_tasks_target": N_TASKS_TARGET,
        "n_tasks_incomplete": max(0, min(N_TASKS_TARGET, len(task_order)) - n_tasks),
        "expected_arm_rows_if_full": EXPECTED_ROWS,
        "full_bank_complete": n_tasks >= N_TASKS_TARGET,
        "deviations": "STUDY2_DEVIATIONS.md",
        "power_note": "n_tasks < 150 is protocol deviation; McNemar paired only on complete tasks",
    }
    by_arm: dict[str, list] = defaultdict(list)
    for r in primary_rows:
        by_arm[r["arm"]].append(r)

    for arm, rs in sorted(by_arm.items()):
        n = len(rs)
        shipped = [r for r in rs if r.get("shipped")]
        k_oracle = sum(1 for r in rs if r.get("oracle_whole_success"))
        lo, hi = wilson(k_oracle, n)
        summary[arm] = {
            "n_tasks": n,
            "oracle_success": k_oracle,
            "oracle_rate": k_oracle / n if n else 0,
            "ci95_wilson": [lo, hi],
            "escalate_rate": sum(1 for r in rs if r.get("escalated")) / n if n else 0,
            "false_release_among_shipped": (
                sum(1 for r in shipped if r.get("false_release")) / len(shipped) if shipped else float("nan")
            ),
            "mean_calls": sum(r["n_calls"] for r in rs) / n if n else 0,
            "utility_grid": utility_grid(primary_rows, arm),
        }

    vac = by_arm.get("VACANT", [])
    summary["mechanism_vacant"] = vacant_mechanism(vac)
    summary["mcnemar_vacant_vs_one_greedy_gate"] = {
        "note": "ONE proxy from VACANT rows; isolates repair contribution",
        **mcnemar_paired(
            vac,
            lambda r: bool(r.get("oracle_whole_success")),
            one_greedy_gate_success,
        ),
    }

    if args.finalize and n_tasks > 0:
        summary["mcnemar_primary_vacant_vs_maj3"] = mcnemar_arms(
            primary_rows, "VACANT", "MAJ3", task_ids=complete_ids
        )
        summary["mcnemar_secondary_vacant_vs_self_refine"] = mcnemar_arms(
            primary_rows, "VACANT", "SELF_REFINE", task_ids=complete_ids
        )
    else:
        summary["primary_status"] = "withheld_until_finalize"

    args.out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {"finalize": args.finalize, "n_tasks_complete": n_tasks, "n_rows_raw": len(answerable)},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()