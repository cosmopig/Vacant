"""Pre-8a20fa5d strict oracle (string-exact) for 0-CPU sensitivity rescore."""
from __future__ import annotations

from typing import Any, Mapping


def oracle_whole_strict(doc: Mapping[str, Any], task: Mapping[str, Any]) -> bool:
    if not task.get("answerable", True):
        return False
    gold = task["gold"]
    for k, gv in gold.items():
        if k == "line_items":
            g_lines = gold["line_items"]
            d_lines = doc.get("line_items") or []
            if len(g_lines) != len(d_lines):
                return False
            for gl, dl in zip(g_lines, d_lines):
                for f in ("desc", "qty", "unit_price", "line_total"):
                    if str(gl.get(f, "")).strip() != str(dl.get(f, "")).strip():
                        return False
        else:
            if str(doc.get(k, "")).strip() != str(gv).strip():
                return False
    return True