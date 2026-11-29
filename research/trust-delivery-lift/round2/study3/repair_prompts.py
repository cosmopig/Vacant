"""Frozen repair prompts (tuned on ≤10 s3 dev tasks only before bank freeze)."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

SYSTEM = (
    "Extract invoice reconciliation JSON with keys: vendor, invoice_date, due_date, currency, "
    "order_id, discount, tax_rate, line_items (array of {desc,qty,unit_price,line_total}), "
    "subtotal, tax, total. Output JSON only."
)

REPAIR_CAP = 400


def full_prompt(task: Mapping[str, Any]) -> str:
    return f"TEXT:\n{task['source_text']}\n\nJSON:"


def evidence_lines(source: str, unlock: set[str], *, max_lines: int = 12) -> str:
    lines = source.splitlines()
    hits: list[str] = []
    for ln in lines:
        if any(re.search(rf"\b{re.escape(str(k))}\b", ln, re.I) for k in unlock):
            hits.append(ln)
        elif any(p in ln.lower() for p in ("subtotal", "tax", "total", "line", "qty", "discount")):
            if len(hits) < max_lines:
                hits.append(ln)
    if not hits:
        hits = lines[:max_lines]
    return "\n".join(hits[:max_lines])


def vacant_repair_prompt(task: Mapping, doc: dict, per: dict, unlock: set[str]) -> str:
    fails = [f"{k}: {msg}" for k, (ok, msg) in per.items() if not ok]
    fields = ", ".join(sorted(unlock))
    ev = evidence_lines(task["source_text"], unlock)
    return (
        full_prompt(task)
        + f"\nContract failed clauses:\n"
        + "\n".join(f"- {x}" for x in fails)
        + f"\nEvidence lines from TEXT:\n{ev}\n"
        + f"Fix ONLY these JSON fields: {fields}. Return JSON with ONLY those keys.\n"
        + f"Current JSON:\n{json.dumps(doc)}\nPATCH JSON:"
    )


def resample_patch_prompt(task: Mapping, doc: dict, unlock: set[str]) -> str:
    fields = ", ".join(sorted(unlock))
    subset = {k: doc.get(k) for k in unlock if k in doc}
    return (
        full_prompt(task)
        + f"\nRegenerate values for ONLY these fields: {fields}. "
        + f"Current partial JSON:\n{json.dumps(subset)}\n"
        + "Output JSON containing ONLY those keys:"
    )