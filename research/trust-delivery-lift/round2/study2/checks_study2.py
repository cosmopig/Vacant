"""Study 2 contract clauses + oracle (no harness-derived field fill)."""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Mapping

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_json_delivery(raw: str) -> dict[str, Any]:
    s = raw.strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```\s*$", "", s)
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return {}
    return obj if isinstance(obj, dict) else {}


def _float(x: Any) -> float | None:
    try:
        return round(float(str(x).replace(",", "")), 2)
    except (TypeError, ValueError):
        return None


def _in_source(val: str, src: str) -> bool:
    v = str(val).strip()
    if not v:
        return False
    return v in src or v.replace(".00", "") in src


def eval_clauses(doc: Mapping[str, Any], task: Mapping[str, Any]) -> tuple[bool, dict[str, tuple[bool, str]], set[str]]:
    """Returns (all_pass, per_clause, unlock_fields)."""
    src = task["source_text"]
    per: dict[str, tuple[bool, str]] = {}
    unlock: set[str] = set()

    items = doc.get("line_items") or []
    if not isinstance(items, list):
        items = []
    ok_lines = True
    for i, ln in enumerate(items):
        if not isinstance(ln, dict):
            ok_lines = False
            unlock.add("line_items")
            continue
        q, up, lt = _float(ln.get("qty")), _float(ln.get("unit_price")), _float(ln.get("line_total"))
        if q is None or up is None or lt is None or abs(q * up - lt) > 0.02:
            ok_lines = False
            unlock.update({"line_items", "subtotal", "tax", "total"})
    per["line_arith"] = (ok_lines, "ok" if ok_lines else "line_mismatch")

    sub = _float(doc.get("subtotal"))
    sum_lines = sum(_float(ln.get("line_total")) or 0.0 for ln in items if isinstance(ln, dict))
    ok_sub = sub is not None and abs(sum_lines - sub) <= 0.02
    per["subtotal_sum"] = (ok_sub, "ok" if ok_sub else "subtotal_mismatch")
    if not ok_sub:
        unlock.update({"line_items", "subtotal", "tax", "total"})

    tr = _float(doc.get("tax_rate"))
    tax = _float(doc.get("tax"))
    ok_tax = tr is not None and sub is not None and tax is not None and abs(round(sub * tr, 2) - tax) <= 0.02
    per["tax_calc"] = (ok_tax, "ok" if ok_tax else "tax_mismatch")
    if not ok_tax:
        unlock.update({"tax_rate", "tax", "subtotal", "total"})

    disc = _float(doc.get("discount")) or 0.0
    tot = _float(doc.get("total"))
    ok_tot = sub is not None and tax is not None and tot is not None and abs(sub + tax - disc - tot) <= 0.02
    per["total_calc"] = (ok_tot, "ok" if ok_tot else "total_mismatch")
    if not ok_tot:
        unlock.update({"discount", "total", "subtotal", "tax"})

    inv, due = str(doc.get("invoice_date", "")), str(doc.get("due_date", ""))
    ok_dates = ISO_DATE.match(inv) and ISO_DATE.match(due) and due >= inv
    per["date_order"] = (ok_dates, "ok" if ok_dates else "date_bad")
    if not ok_dates:
        unlock.update({"invoice_date", "due_date"})

    scalars = [
        "vendor", "currency", "order_id", "subtotal", "tax", "total", "discount", "tax_rate",
        "invoice_date", "due_date",
    ]
    ok_g = True
    for f in scalars:
        if not _in_source(str(doc.get(f, "")), src):
            ok_g = False
            unlock.add(f)
    per["source_grounding"] = (ok_g, "ok" if ok_g else "not_in_source")

    all_ok = all(p for p, _ in per.values())
    return all_ok, per, unlock


def oracle_whole(doc: Mapping[str, Any], task: Mapping[str, Any]) -> bool:
    if not task.get("answerable", True):
        return False
    gold = task["gold"]

    def norm_vendor(v: str) -> str:
        return re.sub(r"[.,]", "", v.lower().strip())

    for k, gv in gold.items():
        if k == "line_items":
            g_lines = gold["line_items"]
            d_lines = doc.get("line_items") or []
            if len(g_lines) != len(d_lines):
                return False
            for gl, dl in zip(g_lines, d_lines):
                for f in ("desc", "qty", "unit_price", "line_total"):
                    if f in ("qty", "unit_price", "line_total"):
                        if _float(gl.get(f)) != _float(dl.get(f)):
                            return False
                    elif str(gl.get(f, "")).strip() != str(dl.get(f, "")).strip():
                        return False
        elif k in ("subtotal", "tax", "total", "discount", "tax_rate"):
            if _float(gv) != _float(doc.get(k)):
                return False
        elif k == "vendor":
            if norm_vendor(str(gv)) != norm_vendor(str(doc.get(k, ""))):
                return False
        elif str(doc.get(k, "")).strip() != str(gv).strip():
            return False
    return True