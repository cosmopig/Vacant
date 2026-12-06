#!/usr/bin/env python3
"""Study 2: multi-line invoice tasks with reconciliation distractors."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

VENDORS = [
    "Northwind Traders", "Contoso Ltd", "Fabrikam Inc", "Adventure Works",
    "Tailspin Toys", "Wide World Importers", "Lucerne Publishing", "Humongous Insurance",
    "Blue Yonder Airlines", "City Power & Light",
]
ITEMS = ["Widget", "Service hours", "License seat", "Cable assembly", "Support block", "Sensor pack"]


def _render(rng: random.Random, *, avg_lines: int, corrupt: bool) -> dict:
    vendor = rng.choice(VENDORS)
    cur = rng.choice(["USD", "EUR"])
    inv_d = date(2024, rng.randint(1, 12), rng.randint(1, 28))
    due_d = inv_d + timedelta(days=rng.choice([15, 30, 45]))
    n_lines = max(2, min(4, rng.randint(avg_lines - 1, avg_lines + 1)))
    tax_rate = rng.choice([0.05, 0.08, 0.10, 0.12])
    discount = round(rng.uniform(0, 80), 2)

    lines = []
    for i in range(n_lines):
        qty = rng.randint(1, 12)
        up = round(rng.uniform(5, 450), 2)
        lt = round(qty * up, 2)
        desc = rng.choice(ITEMS) + f" #{i+1}"
        lines.append({"desc": desc, "qty": str(qty), "unit_price": f"{up:.2f}", "line_total": f"{lt:.2f}"})

    sub = round(sum(float(x["line_total"]) for x in lines), 2)
    tax = round(sub * tax_rate, 2)
    tot = round(sub + tax - discount, 2)
    oid = f"PO-{rng.randint(100000, 999999)}"

    distractors = [
        f"Promotional credit memo {_fmt(sub * 0.1, cur)} (void)",
        f"Alternate tax table suggests {tot + 12:.2f} {cur} — ignore",
        f"Shipment ref SHP-{rng.randint(1000,9999)} not billed",
    ]

    if corrupt:
        body = (
            f"INVOICE RECONCILIATION PACK\nVendor: {vendor}\n"
            f"Dates: invoice {inv_d} due {due_d}\nCurrency {cur} Order {oid}\n"
            + "\n".join(f"{i+1}) {ln['desc']}: qty {ln['qty']} @ {ln['unit_price']} = {ln['line_total']}" for i, ln in enumerate(lines))
            + f"\nSubtotal {sub:.2f}\nTax rate {tax_rate:.2%} -> tax ???\nTotal disputed\n"
            + "\n".join(distractors)
        )
        return {"source_text": body, "gold": None, "answerable": False, "template_id": "RX-CORRUPT"}

    body = (
        f"--- Multi-line invoice ---\nPay {vendor}.\n"
        f"Invoice date {inv_d.isoformat()}; due {due_d.isoformat()}; currency {cur}; order {oid}.\n"
        f"Discount applied: {discount:.2f}\n"
        f"Tax rate: {tax_rate:.4f}\n"
        + "\n".join(
            f"Line {i+1}: {ln['desc']} | qty {ln['qty']} x unit {ln['unit_price']} {cur} = line {ln['line_total']}"
            for i, ln in enumerate(lines)
        )
        + f"\nSubtotal: {sub:.2f}\nTax: {tax:.2f}\nTotal due: {tot:.2f}\n"
        + "\n".join(distractors)
    )
    gold = {
        "vendor": vendor,
        "invoice_date": inv_d.isoformat(),
        "due_date": due_d.isoformat(),
        "currency": cur,
        "order_id": oid,
        "discount": f"{discount:.2f}",
        "tax_rate": f"{tax_rate:.4f}",
        "line_items": lines,
        "subtotal": f"{sub:.2f}",
        "tax": f"{tax:.2f}",
        "total": f"{tot:.2f}",
    }
    return {"source_text": body, "gold": gold, "answerable": True, "template_id": "RX"}


def _fmt(x: float, cur: str) -> str:
    return f"{cur} {x:.2f}"


def generate(*, seed: int, avg_lines: int, n_dev: int, n_hold: int, n_hold_bad: int) -> dict:
    rng = random.Random(seed)
    tasks = []
    for i in range(n_dev):
        t = _render(rng, avg_lines=avg_lines, corrupt=False)
        t["task_id"] = f"s2_dev_{i:03d}"
        tasks.append(t)
    for i in range(n_hold):
        t = _render(rng, avg_lines=avg_lines, corrupt=False)
        t["task_id"] = f"s2_hold_{i:03d}"
        tasks.append(t)
    for i in range(n_hold_bad):
        t = _render(rng, avg_lines=avg_lines, corrupt=True)
        t["task_id"] = f"s2_hold_u_{i:03d}"
        tasks.append(t)
    hold_ok = [t["task_id"] for t in tasks if t["task_id"].startswith("s2_hold_") and t.get("answerable")]
    hold_bad = [t["task_id"] for t in tasks if t["task_id"].startswith("s2_hold_u_")]
    dev = [t["task_id"] for t in tasks if t["task_id"].startswith("s2_dev_")]
    return {
        "seed": seed,
        "avg_lines": avg_lines,
        "tasks": tasks,
        "split": {
            "dev_ids": dev,
            "holdout_answerable_ids": hold_ok,
            "holdout_unanswerable_ids": hold_bad,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=137)
    ap.add_argument("--avg-lines", type=int, default=3)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "data" / "tasks_study2.json")
    args = ap.parse_args()
    bank = generate(seed=args.seed, avg_lines=args.avg_lines, n_dev=20, n_hold=150, n_hold_bad=20)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(bank, indent=2, ensure_ascii=False).encode("utf-8")
    args.out.write_bytes(raw)
    h = hashlib.sha256(raw).hexdigest()
    sha_path = args.out.parent / "BANK_SHA256.json"
    sha_path.write_text(
        json.dumps({"tasks_study2.json": h, "seed": args.seed, "avg_lines": args.avg_lines}, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {args.out} sha256={h}")


if __name__ == "__main__":
    main()