#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parents[1]))
from vacant_network.research import mcnemar_exact


def mcnemar(rows, a, b):
    by: dict[str, dict] = defaultdict(dict)
    for r in rows:
        if not r.get("shipped") and r["arm"] == "VACANT":
            pass
        by[r["task_id"]][r["arm"]] = bool(r.get("oracle_whole_success"))
    bb = cc = 0
    for tid, arms in by.items():
        if a not in arms or b not in arms:
            continue
        if not arms[a] and arms[b]:
            bb += 1
        if arms[a] and not arms[b]:
            cc += 1
    return {"b": bb, "c": cc, "p": mcnemar_exact(bb, cc)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    answerable = [r for r in rows if r["task_id"].startswith("s2_hold_") and not r["task_id"].startswith("s2_hold_u")]
    by_arm: dict[str, list] = defaultdict(list)
    for r in answerable:
        by_arm[r["arm"]].append(r)
    summary = {"n_answerable_rows": len(answerable)}
    for arm, rs in by_arm.items():
        n = len(rs)
        shipped = [r for r in rs if r.get("shipped")]
        summary[arm] = {
            "n": n,
            "oracle_success_shipped": sum(1 for r in shipped if r.get("oracle_whole_success")),
            "oracle_rate_all": sum(1 for r in rs if r.get("oracle_whole_success")) / n if n else 0,
            "escalate_rate": sum(1 for r in rs if r.get("escalated")) / n if n else 0,
            "repair_activation": sum(1 for r in rs if r.get("repair_fired")) / n if n else 0,
            "false_release_among_shipped": sum(1 for r in shipped if r.get("false_release")) / len(shipped) if shipped else float("nan"),
            "mean_calls": sum(r["n_calls"] for r in rs) / n if n else 0,
        }
    if "VACANT" in by_arm and "MAJ3" in by_arm:
        summary["mcnemar_vacant_vs_maj3"] = mcnemar(answerable, "VACANT", "MAJ3")
    if "VACANT" in by_arm and "SELF_REFINE" in by_arm:
        summary["mcnemar_vacant_vs_self_refine"] = mcnemar(answerable, "VACANT", "SELF_REFINE")
    args.out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()