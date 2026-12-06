#!/usr/bin/env python3
"""Study 3: failed-gate cohort McNemar + falsifiers."""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
from vacant_network.research import mcnemar_exact

PRIMARY = ("VACANT_FIXED", "RESAMPLE_PATCH")


def mcnemar_shipped_correct(rows: list[dict], arm_a: str, arm_b: str, *, strict: bool) -> dict:
    key = "shipped_correct_strict" if strict else "shipped_correct_lenient"
    by: dict[str, dict[str, bool]] = defaultdict(dict)
    for r in rows:
        by[r["task_id"]][r["arm"]] = bool(r.get(key))
    bb = cc = 0
    for tid, arms in by.items():
        if arm_a not in arms or arm_b not in arms:
            continue
        a_ok, b_ok = arms[arm_a], arms[arm_b]
        if not a_ok and b_ok:
            bb += 1
        if a_ok and not b_ok:
            cc += 1
    return {
        "arm_a": arm_a,
        "arm_b": arm_b,
        "oracle": "strict" if strict else "lenient",
        "b_a_fail_b_ok": bb,
        "c_a_ok_b_fail": cc,
        "p": mcnemar_exact(bb, cc),
        "n_paired": sum(1 for arms in by.values() if arm_a in arms and arm_b in arms),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    # failed-gate cohort: VACANT_FIXED draft failed (call-1)
    vf = {r["task_id"]: r for r in rows if r["arm"] == "VACANT_FIXED"}
    cohort = [r for r in rows if r["task_id"] in vf and not vf[r["task_id"]]["draft_gate_pass"]]
    repair_rows = [r for r in cohort if r["arm"] in PRIMARY]
    shipped_all = [r for r in rows if r.get("shipped") and r["arm"] in PRIMARY]
    fr = sum(1 for r in shipped_all if r.get("false_release_lenient"))
    summary = {
        "cohort_failed_gate_drafts_n": len({r["task_id"] for r in cohort}),
        "mcnemar_lenient": mcnemar_shipped_correct(cohort, *PRIMARY, strict=False),
        "mcnemar_strict": mcnemar_shipped_correct(cohort, *PRIMARY, strict=True),
        "false_release_among_shipped_k": fr,
        "false_release_among_shipped_n": len(shipped_all),
        "false_release_rate": fr / len(shipped_all) if shipped_all else float("nan"),
        "falsifier_false_release_above_5pct": (fr / len(shipped_all) > 0.05) if shipped_all else None,
        "per_arm": {},
    }
    for arm in ("GATE_ONLY", "VACANT_FIXED", "RESAMPLE_PATCH"):
        rs = [r for r in rows if r["arm"] == arm]
        n = len(rs)
        summary["per_arm"][arm] = {
            "n": n,
            "draft_gate_fail_k": sum(1 for r in rs if not r["draft_gate_pass"]),
            "shipped_k": sum(1 for r in rs if r.get("shipped")),
            "shipped_correct_lenient_k": sum(1 for r in rs if r.get("shipped_correct_lenient")),
            "shipped_correct_strict_k": sum(1 for r in rs if r.get("shipped_correct_strict")),
            "escalate_k": sum(1 for r in rs if r.get("escalated")),
            "field_regression_k": sum(1 for r in rs if r.get("field_regression")),
            "mean_cpu_seconds": sum(r["cpu_seconds"] for r in rs) / n if n else 0,
        }
    args.out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({"cohort": summary["cohort_failed_gate_drafts_n"], "fr_rate": summary["false_release_rate"]}, indent=2))


if __name__ == "__main__":
    main()