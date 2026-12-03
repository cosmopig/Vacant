#!/usr/bin/env python3
"""Post-stop Study 3 reporting only (does not modify frozen harness)."""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
from vacant_network.research import mcnemar_exact

PRIMARY = ("VACANT_FIXED", "RESAMPLE_PATCH")


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return ((c - m) / d, (c + m) / d)


def mcnemar(key: str, rows: list[dict], task_ids: list[str]) -> dict:
    by: dict[str, dict[str, bool]] = defaultdict(dict)
    for r in rows:
        if r["task_id"] not in task_ids:
            continue
        by[r["task_id"]][r["arm"]] = bool(r.get(key))
    bb = cc = n_paired = 0
    for tid in task_ids:
        arms = by.get(tid, {})
        if PRIMARY[0] not in arms or PRIMARY[1] not in arms:
            continue
        n_paired += 1
        a, b = arms[PRIMARY[0]], arms[PRIMARY[1]]
        if not a and b:
            bb += 1
        if a and not b:
            cc += 1
    p = mcnemar_exact(bb, cc)
    return {
        "b_vacant_fail_resample_ok": bb,
        "c_vacant_ok_resample_fail": cc,
        "p_exact_two_sided": p,
        "n_paired": n_paired,
        "direction_favors_vacant": cc > bb,
        "direction_favors_resample": bb > cc,
        "tie_discordant": cc == bb,
        "significant_at_005": p < 0.05,
        "vacant_wins_direction": cc > bb,
        "vacant_wins_both_oracles_required_for_falsifier1_pass": None,
    }


def _vacant_fr_falsifier(rows: list[dict]) -> dict:
    a = arm_realized(rows, "VACANT_FIXED")
    k, n = a["false_release_repaired_shipped_k"], a["false_release_repaired_shipped_n"]
    return {
        "k": k,
        "n": n,
        "rate_ci95": a["false_release_repaired_shipped_rate_ci95"],
        "exceeds_5pct": (k / n > 0.05) if n else None,
    }


def arm_realized(rows: list[dict], arm: str) -> dict:
    rs = [r for r in rows if r["arm"] == arm]
    n = len(rs)
    if not n:
        return {"n": 0}
    shipped = [r for r in rs if r.get("shipped")]
    repaired_shipped = [r for r in shipped if r.get("repair_fired")]
    call1_parse_fail = sum(1 for r in rs if r["n_calls"] == 1 and r.get("escalated") and not (r.get("final") or {}))
    repair_abort = sum(1 for r in rs if r.get("repair_fired") and r.get("escalated"))
    fr_all = sum(1 for r in rs if r.get("false_release_lenient"))
    fr_ship = sum(1 for r in shipped if r.get("false_release_lenient"))
    fr_rep_ship = sum(1 for r in repaired_shipped if r.get("false_release_lenient"))
    return {
        "n": n,
        "mean_n_calls": sum(r["n_calls"] for r in rs) / n,
        "mean_cpu_seconds": sum(r["cpu_seconds"] for r in rs) / n,
        "mean_total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs) / n,
        "call1_parse_fail_k": call1_parse_fail,
        "repair_then_escalate_k": repair_abort,
        "shipped_k": len(shipped),
        "repaired_then_shipped_k": len(repaired_shipped),
        "false_release_among_all_k": fr_all,
        "false_release_among_all_n": n,
        "false_release_among_all_rate_ci95": list(wilson(fr_all, n)),
        "false_release_among_shipped_k": fr_ship,
        "false_release_among_shipped_n": len(shipped),
        "false_release_among_shipped_rate_ci95": list(wilson(fr_ship, len(shipped))) if shipped else [None, None],
        "false_release_repaired_shipped_k": fr_rep_ship,
        "false_release_repaired_shipped_n": len(repaired_shipped),
        "false_release_repaired_shipped_rate_ci95": list(wilson(fr_rep_ship, len(repaired_shipped)))
        if repaired_shipped
        else [None, None],
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--bank", type=Path, required=True)
    ap.add_argument("--cutoff-taipei", default="2026-11-29 10:45")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text())
    order = bank["split"]["study3_holdout_ids"]
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    n_rows = len(rows)
    # complete triplets in bank order
    by_task: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        by_task[r["task_id"]].add(r["arm"])
    complete = [tid for tid in order if all(a in by_task.get(tid, set()) for a in ("GATE_ONLY", "VACANT_FIXED", "RESAMPLE_PATCH"))]
    vf = {r["task_id"]: r for r in rows if r["arm"] == "VACANT_FIXED" and r["task_id"] in complete}
    cohort = [tid for tid in complete if not vf[tid]["draft_gate_pass"]]
    cohort_rows = [r for r in rows if r["task_id"] in cohort]
    m_len = mcnemar("shipped_correct_lenient", cohort_rows, cohort)
    m_str = mcnemar("shipped_correct_strict", cohort_rows, cohort)
    m_len["vacant_wins_both_oracles_required_for_falsifier1_pass"] = bool(
        m_len["vacant_wins_direction"] and m_str["vacant_wins_direction"]
    )
    m_str["vacant_wins_both_oracles_required_for_falsifier1_pass"] = bool(
        m_len["vacant_wins_direction"] and m_str["vacant_wins_direction"]
    )
    pooled_shipped = [r for r in rows if r.get("shipped") and r["arm"] in PRIMARY]
    fr_pool = sum(1 for r in pooled_shipped if r.get("false_release_lenient"))
    out = {
        "freeze": "data/FREEZE_SHA256.json",
        "censoring": {
            "execution_order": "per task_id in bank order; arms GATE_ONLY → VACANT_FIXED → RESAMPLE_PATCH (harness_study3.py)",
            "cutoff_generation_taipei": args.cutoff_taipei,
            "n_rows_at_analysis": n_rows,
            "n_tasks_complete_triplets": len(complete),
            "n_tasks_incomplete": len(order) - len(complete),
            "last_complete_task_index": order.index(complete[-1]) if complete else None,
            "mde_note_pp": "~12-15 on failed-gate cohort if n≈60",
            "cohort_failed_gate_n": len(cohort),
        },
        "arm_parity_from_frozen_harness": {
            "harness_sha256": "6273390e9d842ff89dfdaff2c9cd9f8e314a01254825719a455722c6bbf551cb",
            "VACANT_FIXED": "max_extra=2 repair; temp 0.2; clause+evidence prompt; merge_patch; parse fail→break keep draft",
            "RESAMPLE_PATCH": "max_extra=2; temp 0.7; no clause feedback; merge_patch; parse fail→break keep draft",
            "GATE_ONLY": "1 call greedy; fail→ESCALATE",
            "primary_confound_note": "VACANT vs RESAMPLE differ in repair temperature and prompt; same max_extra and cap",
        },
        "realized_per_arm": {a: arm_realized(rows, a) for a in ("GATE_ONLY", "VACANT_FIXED", "RESAMPLE_PATCH")},
        "primary_cohort_failed_gate": {
            "n": len(cohort),
            "mcnemar_shipped_correct_lenient": m_len,
            "mcnemar_shipped_correct_strict": m_str,
            "falsifier_1_not_falsified_direction": m_len["vacant_wins_both_oracles_required_for_falsifier1_pass"],
            "falsifier_1_significant_lift": m_len["significant_at_005"] and m_len["vacant_wins_direction"],
        },
        "falsifier_2_pooled_disclosure": {
            "prereg_pooled_both_repair_arms": True,
            "false_release_among_shipped_k": fr_pool,
            "false_release_among_shipped_n": len(pooled_shipped),
            "rate": fr_pool / len(pooled_shipped) if pooled_shipped else None,
            "ci95_wilson": list(wilson(fr_pool, len(pooled_shipped))) if pooled_shipped else [None, None],
            "exceeds_5pct": (fr_pool / len(pooled_shipped) > 0.05) if pooled_shipped else None,
        },
        "falsifier_2_vacant_repaired_only": _vacant_fr_falsifier(rows),
        "scope": "answerable synthetic s3_hold_* only; GATE_ONLY descriptive",
    }
    args.out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"complete": len(complete), "cohort": len(cohort)}, indent=2))


if __name__ == "__main__":
    main()