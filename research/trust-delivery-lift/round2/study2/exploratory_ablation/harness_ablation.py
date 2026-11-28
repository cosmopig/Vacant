#!/usr/bin/env python3
"""POST-HOC: RESAMPLE3 vs VACANT_FIXED (see PREREG_ABLATION_POSTHOC.md)."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

S2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(S2.parent))
sys.path.insert(0, str(S2))

from backends_r2 import GenResult, SmallLM  # noqa: E402
from checks_study2 import eval_clauses, oracle_whole, parse_json_delivery  # noqa: E402
from harness_study2 import SYSTEM, _row, full_prompt  # noqa: E402


def merge_unlocked(base: dict, patch: dict, unlock: set[str]) -> dict:
    out = dict(base)
    for k in unlock:
        if k in patch:
            out[k] = patch[k]
    return out


def run_resample3(task: dict, lm: SmallLM) -> dict:
    calls: list[GenResult] = []
    r0 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400)
    calls.append(r0)
    candidates = [parse_json_delivery(r0.text)]
    for _ in range(2):
        if len(calls) >= 3:
            break
        r = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400, temperature=0.7)
        calls.append(r)
        candidates.append(parse_json_delivery(r.text))
    shipped_calls = calls
    for i, doc in enumerate(candidates):
        ok, _, _ = eval_clauses(doc, task)
        if ok:
            return _row(
                task,
                "RESAMPLE3",
                doc,
                shipped_calls[: i + 1],
                shipped=True,
                escalated=False,
                draft_doc=candidates[0],
            )
    doc = candidates[-1]
    return _row(task, "RESAMPLE3", doc, calls, shipped=False, escalated=True, draft_doc=candidates[0])


def run_vacant_fixed(task: dict, lm: SmallLM, max_extra: int = 2) -> dict:
    calls: list[GenResult] = []
    r1 = lm.generate(SYSTEM, full_prompt(task), max_new_tokens=400)
    calls.append(r1)
    doc = parse_json_delivery(r1.text)
    draft = dict(doc) if doc else {}
    if not doc:
        doc = {}
    ok, _, unlock = eval_clauses(doc, task)
    extra = 0
    while not ok and extra < max_extra:
        extra += 1
        fields = ", ".join(sorted(unlock))
        u = full_prompt(task) + f"\nContract failed. Fix ONLY these fields: {fields}. Current JSON:\n{json.dumps(doc)}\nJSON:"
        r = lm.generate(SYSTEM, u, max_new_tokens=400, temperature=0.2)
        calls.append(r)
        patch = parse_json_delivery(r.text)
        if patch:
            doc = merge_unlocked(doc, patch, set(unlock))
        ok, _, unlock = eval_clauses(doc, task)
    if ok:
        return _row(task, "VACANT_FIXED", doc, calls, shipped=True, escalated=False, draft_doc=draft)
    return _row(task, "VACANT_FIXED", doc, calls, shipped=False, escalated=True, draft_doc=draft)


ARM_FN = {"RESAMPLE3": run_resample3, "VACANT_FIXED": run_vacant_fixed}


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", type=Path, default=S2 / "data" / "tasks_study2.json")
    ap.add_argument("--limit", type=int, default=70)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "data")
    args = ap.parse_args()
    bank = json.loads(args.bank.read_text(encoding="utf-8"))
    by_id = {t["task_id"]: t for t in bank["tasks"]}
    ids = bank["split"]["holdout_answerable_ids"][: args.limit]
    spec = {
        "label": "posthoc_ablation",
        "arms": list(ARM_FN),
        "limit": args.limit,
        "harness_ablation_py": sha256_file(Path(__file__)),
        "checks_study2_py": sha256_file(S2 / "checks_study2.py"),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "SPEC_SHA256.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
    lm = SmallLM("Qwen/Qwen2.5-0.5B-Instruct")
    rows_path = args.out / "rows.jsonl"
    done: set[tuple[str, str]] = set()
    if rows_path.is_file():
        for line in rows_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done.add((r["task_id"], r["arm"]))
    with rows_path.open("a", encoding="utf-8") as fout:
        for tid in ids:
            task = by_id[tid]
            for arm, fn in ARM_FN.items():
                if (tid, arm) in done:
                    continue
                row = fn(task, lm)
                fout.write(json.dumps(row, ensure_ascii=False) + "\n")
                fout.flush()
                print(tid, arm, row["shipped"], row["oracle_whole_success"])


if __name__ == "__main__":
    main()