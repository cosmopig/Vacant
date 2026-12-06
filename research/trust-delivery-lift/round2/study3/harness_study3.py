#!/usr/bin/env python3
"""Study 3: VACANT_FIXED vs RESAMPLE_PATCH vs GATE_ONLY."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

S3 = Path(__file__).resolve().parent
S2 = S3.parent / "study2"
sys.path.insert(0, str(S3.parent))
sys.path.insert(0, str(S2))
sys.path.insert(0, str(S3))

from backends_r2 import GenResult, SmallLM  # noqa: E402
from checks_study2 import eval_clauses, oracle_whole, parse_json_delivery  # noqa: E402
from checks_study2_strict import oracle_whole_strict  # noqa: E402
from repair_prompts import (  # noqa: E402
    REPAIR_CAP,
    SYSTEM,
    full_prompt,
    resample_patch_prompt,
    vacant_repair_prompt,
)


def merge_patch(base: dict, patch: dict, unlock: set[str]) -> dict:
    out = dict(base)
    for k in unlock:
        if k in patch and patch[k] is not None:
            out[k] = patch[k]
    return out


def _row(task: dict, arm: str, doc: dict, calls: list[GenResult], *, shipped: bool, escalated: bool, draft_doc: dict) -> dict:
    ora = oracle_whole(doc, task) if shipped else False
    ora_s = oracle_whole_strict(doc, task) if shipped else False
    vis, per, _ = eval_clauses(doc, task)
    d_vis, _, _ = eval_clauses(draft_doc, task)
    d_ora = oracle_whole(draft_doc, task)
    return {
        "task_id": task["task_id"],
        "arm": arm,
        "shipped": shipped,
        "escalated": escalated,
        "draft_gate_pass": d_vis,
        "draft_oracle_success": d_ora,
        "oracle_whole_success": ora,
        "oracle_strict_success": ora_s,
        "shipped_correct_lenient": shipped and ora,
        "shipped_correct_strict": shipped and ora_s,
        "visible_all_pass": vis,
        "repair_fired": len(calls) > 1,
        "n_calls": len(calls),
        "false_release_lenient": shipped and not ora,
        "false_release_strict": shipped and not ora_s,
        "field_regression": d_ora and shipped and not ora,
        "prompt_tokens": sum(c.prompt_tokens for c in calls),
        "completion_tokens": sum(c.completion_tokens for c in calls),
        "cpu_seconds": sum(c.latency_s for c in calls),
        "final": doc,
    }


def run_gate_only(task: dict, lm: SmallLM) -> dict:
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=REPAIR_CAP)
    doc = parse_json_delivery(r1.text) or {}
    if not doc:
        return _row(task, "GATE_ONLY", doc, [r1], shipped=False, escalated=True, draft_doc={})
    draft = dict(doc)
    ok, _, _ = eval_clauses(doc, task)
    if ok:
        return _row(task, "GATE_ONLY", doc, [r1], shipped=True, escalated=False, draft_doc=draft)
    return _row(task, "GATE_ONLY", doc, [r1], shipped=False, escalated=True, draft_doc=draft)


def run_vacant_fixed(task: dict, lm: SmallLM, max_extra: int = 2) -> dict:
    calls: list[GenResult] = []
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=REPAIR_CAP)
    calls.append(r1)
    doc = parse_json_delivery(r1.text)
    if not doc:
        return _row(task, "VACANT_FIXED", {}, [r1], shipped=False, escalated=True, draft_doc={})
    draft = dict(doc)
    ok, per, unlock = eval_clauses(doc, task)
    extra = 0
    while not ok and extra < max_extra:
        extra += 1
        u = vacant_repair_prompt(task, doc, per, unlock)
        r = lm.generate(SYSTEM, u, max_new_tokens=REPAIR_CAP, temperature=0.2)
        calls.append(r)
        patch = parse_json_delivery(r.text)
        if not patch:
            break
        doc = merge_patch(doc, patch, set(unlock))
        ok, per, unlock = eval_clauses(doc, task)
    if ok:
        return _row(task, "VACANT_FIXED", doc, calls, shipped=True, escalated=False, draft_doc=draft)
    return _row(task, "VACANT_FIXED", doc, calls, shipped=False, escalated=True, draft_doc=draft)


def run_resample_patch(task: dict, lm: SmallLM, max_extra: int = 2) -> dict:
    calls: list[GenResult] = []
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=REPAIR_CAP)
    calls.append(r1)
    doc = parse_json_delivery(r1.text)
    if not doc:
        return _row(task, "RESAMPLE_PATCH", {}, [r1], shipped=False, escalated=True, draft_doc={})
    draft = dict(doc)
    ok, _, unlock = eval_clauses(doc, task)
    extra = 0
    while not ok and extra < max_extra:
        extra += 1
        u = resample_patch_prompt(task, doc, unlock)
        r = lm.generate(SYSTEM, u, max_new_tokens=REPAIR_CAP, temperature=0.7)
        calls.append(r)
        patch = parse_json_delivery(r.text)
        if not patch:
            break
        doc = merge_patch(doc, patch, set(unlock))
        ok, _, unlock = eval_clauses(doc, task)
    if ok:
        return _row(task, "RESAMPLE_PATCH", doc, calls, shipped=True, escalated=False, draft_doc=draft)
    return _row(task, "RESAMPLE_PATCH", doc, calls, shipped=False, escalated=True, draft_doc=draft)


ARM_FN = {
    "GATE_ONLY": lambda t, lm: run_gate_only(t, lm),
    "VACANT_FIXED": lambda t, lm: run_vacant_fixed(t, lm),
    "RESAMPLE_PATCH": lambda t, lm: run_resample_patch(t, lm),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", type=Path, default=S3 / "data" / "tasks_study3.json")
    ap.add_argument("--split", default="study3_holdout_ids")
    ap.add_argument("--arms", default="GATE_ONLY,VACANT_FIXED,RESAMPLE_PATCH")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text(encoding="utf-8"))
    by_id = {t["task_id"]: t for t in bank["tasks"]}
    ids = bank["split"][args.split]
    if args.limit:
        ids = ids[: args.limit]
    tasks = [by_id[i] for i in ids]
    lm = SmallLM("Qwen/Qwen2.5-0.5B-Instruct")
    arms = [a.strip() for a in args.arms.split(",") if a.strip()]
    args.out.mkdir(parents=True, exist_ok=True)
    rows_path = args.out / "rows.jsonl"
    done: set[tuple[str, str]] = set()
    if rows_path.is_file():
        for line in rows_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["task_id"], r["arm"]))
    with rows_path.open("a", encoding="utf-8") as fout:
        for task in tasks:
            for arm in arms:
                if (task["task_id"], arm) in done:
                    continue
                row = ARM_FN[arm](task, lm)
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                fout.flush()
                print(task["task_id"], arm, "draft_gate", row["draft_gate_pass"], "ship", row["shipped"])


if __name__ == "__main__":
    main()