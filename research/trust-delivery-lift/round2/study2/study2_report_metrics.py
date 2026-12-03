#!/usr/bin/env python3
"""0-CPU: denominators, costs, ONE proxies, oracle discrepancy categories for REPORT."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from checks_study2 import oracle_whole
from checks_study2_strict import oracle_whole_strict


def false_release_counts(rows: list[dict]) -> dict:
    n = len(rows)
    shipped = [r for r in rows if r.get("shipped")]
    return {
        "n": n,
        "shipped_k": len(shipped),
        "false_release_among_all_k": sum(1 for r in rows if r.get("false_release")),
        "escalate_k": sum(1 for r in rows if r.get("escalated")),
        "false_release_among_shipped_k": sum(1 for r in shipped if r.get("false_release")),
    }


def cost_stats(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {}
    return {
        "mean_cpu_seconds": sum(r["cpu_seconds"] for r in rows) / n,
        "mean_prompt_tokens": sum(r["prompt_tokens"] for r in rows) / n,
        "mean_completion_tokens": sum(r["completion_tokens"] for r in rows) / n,
        "mean_total_tokens": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rows) / n,
        "sum_cpu_seconds": sum(r["cpu_seconds"] for r in rows),
    }


def one_greedy_gate_oracle(r: dict, task: dict) -> bool:
    """Draft oracle when repair did not fire (same success bit as recompute ONE+gate)."""
    if r.get("repair_fired"):
        return bool(r.get("oracle_whole_success")) and bool(r.get("draft_oracle_success"))
    return bool(r.get("draft_oracle_success")) and oracle_whole(r.get("final") or {}, task)


def vacant_one_proxies(vac_rows: list[dict], bank: dict) -> dict:
    n = len(vac_rows)
    repair = [r for r in vac_rows if r.get("repair_fired")]
    trunc = sum(1 for r in repair if r.get("final") == {})
    draft_oracle = sum(1 for r in vac_rows if r.get("draft_oracle_success"))
    final_oracle = sum(1 for r in vac_rows if r.get("oracle_whole_success"))
    gate_match = sum(
        1
        for r in vac_rows
        if bool(r.get("oracle_whole_success"))
        == bool(r.get("draft_oracle_success") and not r.get("repair_fired"))
    )
    return {
        "n": n,
        "one_greedy_draft_oracle_k": draft_oracle,
        "one_greedy_draft_oracle_rate": draft_oracle / n if n else 0,
        "final_oracle_k": final_oracle,
        "one_plus_gate_oracle_match_final_k": gate_match,
        "repair_fired_k": len(repair),
        "truncation_empty_final_among_repair_k": trunc,
    }


def discrepancy_category(doc: dict, task: dict) -> str:
    if not oracle_whole(doc, task):
        return "lenient_fail"
    if oracle_whole_strict(doc, task):
        return "both_pass"
    gold = task["gold"]
    for k in sorted(gold.keys()):
        if k == "line_items":
            g_lines = gold["line_items"]
            d_lines = doc.get("line_items") or []
            if len(g_lines) != len(d_lines):
                return "strict_line_items_len"
            for gl, dl in zip(g_lines, d_lines):
                for f in ("desc", "qty", "unit_price", "line_total"):
                    if str(gl.get(f, "")).strip() != str(dl.get(f, "")).strip():
                        return "strict_line_items_field"
        elif k == "vendor":
            if str(doc.get(k, "")).strip() != str(gold[k]).strip():
                return "strict_vendor_string"
        else:
            if str(doc.get(k, "")).strip() != str(gold[k]).strip():
                if k in ("subtotal", "tax", "total", "discount", "tax_rate"):
                    return "strict_numeric_string"
                return f"strict_field_{k}"
    return "strict_other"


def lenient_strict_breakdown(shipped_rows: list[dict], bank: dict) -> dict:
    cats = Counter()
    for r in shipped_rows:
        cat = discrepancy_category(r.get("final") or {}, bank[r["task_id"]])
        cats[cat] += 1
    return dict(cats)


def unanswerable_summary(rows: list[dict]) -> dict:
    by_arm: dict[str, list] = defaultdict(list)
    for r in rows:
        by_arm[r["arm"]].append(r)
    out = {}
    for arm, rs in by_arm.items():
        n = len(rs)
        out[arm] = {
            "n": n,
            "escalate_k": sum(1 for r in rs if r.get("escalated")),
            "shipped_k": sum(1 for r in rs if r.get("shipped")),
            "false_abstention_k": sum(1 for r in rs if r.get("escalated") and not r.get("shipped")),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--bank", type=Path, default=Path(__file__).parent / "data" / "tasks_study2.json")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--unanswerable-rows", type=Path, default=None)
    args = ap.parse_args()
    bank = {t["task_id"]: t for t in json.loads(args.bank.read_text())["tasks"]}
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    by_arm: dict[str, list] = defaultdict(list)
    for r in rows:
        by_arm[r["arm"]].append(r)
    out = {
        "mcnemar_legend": {
            "b": "VACANT fail & MAJ3 ok",
            "c": "VACANT ok & MAJ3 fail",
        },
        "per_arm": {},
        "lenient_vs_strict_shipped_only": {},
        "vacant_one": vacant_one_proxies(by_arm.get("VACANT", []), bank),
    }
    for arm, rs in sorted(by_arm.items()):
        shipped = [r for r in rs if r.get("shipped")]
        out["per_arm"][arm] = {**false_release_counts(rs), **cost_stats(rs)}
        out["lenient_vs_strict_shipped_only"][arm] = lenient_strict_breakdown(shipped, bank)
    if args.unanswerable_rows and args.unanswerable_rows.is_file():
        ur = [json.loads(l) for l in args.unanswerable_rows.read_text().splitlines() if l.strip()]
        out["unanswerable_exploratory"] = unanswerable_summary(ur)
    args.out.write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()