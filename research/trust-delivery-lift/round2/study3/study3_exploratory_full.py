#!/usr/bin/env python3
"""EXPLORATORY post-hoc: full n=120 + intersection cohort (does not change prereg primary)."""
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


def arm_stats(rows: list[dict], arm: str) -> dict:
    rs = [r for r in rows if r["arm"] == arm]
    n = len(rs)
    shipped = [r for r in rs if r.get("shipped")]
    return {
        "n": n,
        "draft_gate_pass_k": sum(1 for r in rs if r.get("draft_gate_pass")),
        "call1_parse_fail_proxy_k": sum(1 for r in rs if r["n_calls"] == 1 and r.get("escalated") and not (r.get("final") or {})),
        "shipped_k": len(shipped),
        "shipped_correct_lenient_k": sum(1 for r in rs if r.get("shipped_correct_lenient")),
        "shipped_correct_strict_k": sum(1 for r in rs if r.get("shipped_correct_strict")),
        "escalate_k": sum(1 for r in rs if r.get("escalated")),
        "false_release_lenient_k_shipped": sum(1 for r in shipped if r.get("false_release_lenient")),
        "false_release_strict_k_shipped": sum(1 for r in shipped if r.get("false_release_strict")),
        "false_withhold_k": sum(1 for r in rs if r.get("draft_oracle_success") and r.get("escalated")),
        "mean_n_calls": sum(r["n_calls"] for r in rs) / n if n else 0,
        "mean_total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs) / n if n else 0,
        "mean_cpu_seconds": sum(r["cpu_seconds"] for r in rs) / n if n else 0,
    }


def mcnemar(key: str, rows: list[dict], task_ids: list[str]) -> dict:
    by: dict[str, dict[str, bool]] = defaultdict(dict)
    for r in rows:
        if r["task_id"] in task_ids:
            by[r["task_id"]][r["arm"]] = bool(r.get(key))
    bb = cc = 0
    for tid in task_ids:
        arms = by.get(tid, {})
        if PRIMARY[0] not in arms or PRIMARY[1] not in arms:
            continue
        a, b = arms[PRIMARY[0]], arms[PRIMARY[1]]
        if not a and b:
            bb += 1
        if a and not b:
            cc += 1
    return {
        "arm_a": PRIMARY[0],
        "arm_b": PRIMARY[1],
        "a": "shipped-correct lenient" if "lenient" in key else "shipped-correct strict",
        "b": f"{PRIMARY[0]} fail & {PRIMARY[1]} ok",
        "c": f"{PRIMARY[0]} ok & {PRIMARY[1]} fail",
        "b_count": bb,
        "c_count": cc,
        "p_exact": mcnemar_exact(bb, cc),
        "n_paired": sum(1 for tid in task_ids if PRIMARY[0] in by.get(tid, {}) and PRIMARY[1] in by.get(tid, {})),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--bank", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text())
    order = bank["split"]["study3_holdout_ids"]
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    hold = [r for r in rows if r["task_id"] in order]
    by_task: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in hold:
        by_task[r["task_id"]][r["arm"]] = r
    intersect = [
        tid
        for tid in order
        if all(a in by_task.get(tid, {}) for a in ("GATE_ONLY", "VACANT_FIXED", "RESAMPLE_PATCH"))
        and not by_task[tid]["VACANT_FIXED"]["draft_gate_pass"]
        and not by_task[tid]["RESAMPLE_PATCH"]["draft_gate_pass"]
    ]
    out = {
        "label": "EXPLORATORY_POSTHOC",
        "why_call1_diverges": (
            "Each arm runs its own independent greedy generate() per task (harness loops arms separately); "
            "call-1 is not a shared frozen draft across arms. Residual differences in pass/parse rates "
            "reflect separate decoding + arm-specific empty-parse handling (GATE_ONLY coerces missing JSON to {})."
        ),
        "full_n120_per_arm": {a: arm_stats(hold, a) for a in ("GATE_ONLY", "VACANT_FIXED", "RESAMPLE_PATCH")},
        "mcnemar_full_n120_lenient": mcnemar("shipped_correct_lenient", hold, order),
        "mcnemar_full_n120_strict": mcnemar("shipped_correct_strict", hold, order),
        "cohort_intersection_both_call1_fail_n": len(intersect),
        "mcnemar_intersection_lenient": mcnemar("shipped_correct_lenient", hold, intersect),
        "mcnemar_intersection_strict": mcnemar("shipped_correct_strict", hold, intersect),
    }
    args.out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"intersect": len(intersect)}, indent=2))


if __name__ == "__main__":
    main()