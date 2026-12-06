#!/usr/bin/env python3
"""Study 2 harness: MAJ3, SELF_REFINE, VACANT (≤3 calls/doc)."""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

S2 = Path(__file__).resolve().parent
ROOT = S2.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(S2))

from backends_r2 import GenResult, SmallLM  # noqa: E402
from checks_study2 import eval_clauses, oracle_whole, parse_json_delivery  # noqa: E402

SYSTEM = (
    "Extract invoice reconciliation JSON with keys: vendor, invoice_date, due_date, currency, "
    "order_id, discount, tax_rate, line_items (array of {desc,qty,unit_price,line_total}), "
    "subtotal, tax, total. Output JSON only."
)


def full_prompt(task: dict) -> str:
    return f"TEXT:\n{task['source_text']}\n\nJSON:"


def _row(task: dict, arm: str, doc: dict, calls: list[GenResult], *, shipped: bool, escalated: bool, draft_doc: dict) -> dict:
    ora = oracle_whole(doc, task) if shipped and task.get("answerable", True) else False
    vis, _, _ = eval_clauses(doc, task)
    draft_ora = oracle_whole(draft_doc, task) if task.get("answerable", True) else False
    return {
        "task_id": task["task_id"],
        "arm": arm,
        "shipped": shipped,
        "escalated": escalated,
        "oracle_whole_success": ora,
        "visible_all_pass": vis,
        "repair_fired": len(calls) > 1,
        "n_calls": len(calls),
        "draft_oracle_success": draft_ora,
        "false_release": shipped and not ora,
        "prompt_tokens": sum(c.prompt_tokens for c in calls),
        "completion_tokens": sum(c.completion_tokens for c in calls),
        "cpu_seconds": sum(c.latency_s for c in calls),
        "final": doc,
    }


def run_one(task: dict, lm: SmallLM) -> dict:
    r = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400)
    doc = parse_json_delivery(r.text)
    ok, _, _ = eval_clauses(doc, task)
    shipped = ok
    return _row(task, "ONE", doc, [r], shipped=shipped, escalated=not ok, draft_doc=doc)


def run_maj3(task: dict, lm: SmallLM, rng: random.Random) -> dict:
    docs: list[dict] = []
    calls: list[GenResult] = []
    for _ in range(3):
        r = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400, temperature=0.7)
        calls.append(r)
        docs.append(parse_json_delivery(r.text))
    merged: dict = {}
    scalar_keys = [
        "vendor", "invoice_date", "due_date", "currency", "order_id",
        "discount", "tax_rate", "subtotal", "tax", "total",
    ]
    for k in scalar_keys:
        vals = [str(d.get(k, "")) for d in docs if d.get(k)]
        merged[k] = Counter(vals).most_common(1)[0][0] if vals else ""
    merged["line_items"] = docs[0].get("line_items") or []
    ok, _, _ = eval_clauses(merged, task)
    return _row(task, "MAJ3", merged, calls, shipped=ok, escalated=not ok, draft_doc=docs[0])


def run_self_refine(task: dict, lm: SmallLM) -> dict:
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400)
    u = full_prompt(task) + f"\nPrior JSON:\n{r1.text}\n\nVerify arithmetic and dates; output corrected JSON only:"
    r2 = lm.generate(SYSTEM, u, max_new_tokens=400, temperature=0.3)
    doc = parse_json_delivery(r2.text)
    ok, _, _ = eval_clauses(doc, task)
    return _row(task, "SELF_REFINE", doc, [r1, r2], shipped=ok, escalated=not ok, draft_doc=parse_json_delivery(r1.text))


def run_vacant(task: dict, lm: SmallLM, max_extra: int = 2) -> dict:
    calls: list[GenResult] = []
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400)
    calls.append(r1)
    doc = parse_json_delivery(r1.text)
    draft = dict(doc)
    ok, _, unlock = eval_clauses(doc, task)
    extra = 0
    while not ok and extra < max_extra:
        extra += 1
        fields = ", ".join(sorted(unlock)[:6])
        u = full_prompt(task) + f"\nContract failed. Fix ONLY these fields: {fields}. Current JSON:\n{json.dumps(doc)}\nJSON:"
        r = lm.generate(SYSTEM, u, max_new_tokens=200, temperature=0.2)
        calls.append(r)
        doc = parse_json_delivery(r.text)
        ok, _, unlock = eval_clauses(doc, task)
    if ok:
        return _row(task, "VACANT", doc, calls, shipped=True, escalated=False, draft_doc=draft)
    return _row(task, "VACANT", doc, calls, shipped=False, escalated=True, draft_doc=draft)


ARM_FN = {
    "ONE": lambda t, lm, r: run_one(t, lm),
    "MAJ3": lambda t, lm, r: run_maj3(t, lm, r),
    "SELF_REFINE": lambda t, lm, r: run_self_refine(t, lm),
    "VACANT": lambda t, lm, r: run_vacant(t, lm),
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", type=Path, default=Path(__file__).parent / "data" / "tasks_study2.json")
    ap.add_argument(
        "--split",
        choices=("dev_ids", "holdout_answerable_ids", "holdout_unanswerable_ids"),
        default="dev_ids",
    )
    ap.add_argument("--arms", default="ONE")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text(encoding="utf-8"))
    by_id = {t["task_id"]: t for t in bank["tasks"]}
    ids = bank["split"][args.split]
    tasks = [by_id[i] for i in ids]
    if args.limit:
        tasks = tasks[: args.limit]
    lm = SmallLM("Qwen/Qwen2.5-0.5B-Instruct")
    rng = random.Random(bank.get("seed", 0))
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
                row = ARM_FN[arm](task, lm, rng)
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                fout.flush()
                print(task["task_id"], arm, "ship", row["shipped"], "esc", row["escalated"], "ora", row["oracle_whole_success"])


if __name__ == "__main__":
    main()