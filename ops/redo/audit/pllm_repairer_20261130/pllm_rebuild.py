#!/usr/bin/env python3
"""Mechanical P-LLM report rebuild and byte-level row-lock audit."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pllm_common import NOT_FOUND, duplicate_row_labels, write_json, write_text  # noqa: E402


def usable_value(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    if value == NOT_FOUND or value.strip() == "" or "\n" in value or "\r" in value:
        return None
    return value


def _line_claim(line: str, claims: Sequence[Mapping[str, Any]]) -> str | None:
    for claim in claims:
        if line.startswith(str(claim["template_line"])):
            return str(claim["id"])
    return None


def exact_claim_lines(text: str, claims: Sequence[Mapping[str, Any]]) -> tuple[dict[str, str], dict[str, int]]:
    first: dict[str, str] = {}
    counts: dict[str, int] = {str(c["id"]): 0 for c in claims}
    for line in text.splitlines():
        cid = _line_claim(line, claims)
        if cid is None:
            continue
        counts[cid] += 1
        first.setdefault(cid, line)
    return first, counts


def nonclaim_lines(text: str, claims: Sequence[Mapping[str, Any]]) -> list[str]:
    return [line for line in text.splitlines() if _line_claim(line, claims) is None]


def rebuild_report(c0_text: str, claims: Sequence[Mapping[str, Any]], flagged_ids: Sequence[str],
                   extracted_by_label: Mapping[str, Any], adopted: bool) -> tuple[str, dict[str, Any]]:
    if not adopted:
        audit = audit_row_lock(c0_text, c0_text, claims, flagged_ids)
        return c0_text, audit
    flagged = set(flagged_ids)
    duplicate_labels = duplicate_row_labels(claims)
    claim_order = [str(c["id"]) for c in claims]
    values: dict[str, str] = {}
    for claim in claims:
        cid = str(claim["id"])
        if cid not in flagged or str(claim["label"]) in duplicate_labels:
            continue
        val = usable_value(extracted_by_label.get(str(claim["label"])))
        if val is not None:
            values[cid] = val
    lines = c0_text.splitlines(keepends=True)
    existing: dict[str, int] = {}
    original_counts: dict[str, int] = {cid: 0 for cid in claim_order}
    for idx, line in enumerate(lines):
        cid = _line_claim(line.rstrip("\r\n"), claims)
        if cid is not None:
            original_counts[cid] += 1
            existing.setdefault(cid, idx)
    harness_errors: list[str] = []
    if any(n > 1 for n in original_counts.values()):
        harness_errors.append("duplicate_claim_line_in_c0")
    out = list(lines)
    for cid, val in values.items():
        idx = existing.get(cid)
        if idx is None:
            continue
        ending = "\n" if out[idx].endswith("\n") else ""
        if out[idx].endswith("\r\n"):
            ending = "\r\n"
        claim = next(c for c in claims if str(c["id"]) == cid)
        out[idx] = str(claim["template_line"]) + val + ending
    missing_targets = [cid for cid in claim_order if cid in values and cid not in existing]
    before: dict[str, list[str]] = {}
    after: dict[str, list[str]] = {}
    unanchored: list[str] = []
    for cid in missing_targets:
        pos = claim_order.index(cid)
        next_existing = next((x for x in claim_order[pos + 1:] if x in existing), None)
        prev_existing = next((x for x in reversed(claim_order[:pos]) if x in existing), None)
        if next_existing is not None:
            before.setdefault(next_existing, []).append(cid)
        elif prev_existing is not None:
            after.setdefault(prev_existing, []).append(cid)
        else:
            unanchored.append(cid)
    def render_missing(cid: str) -> str:
        claim = next(c for c in claims if str(c["id"]) == cid)
        return str(claim["template_line"]) + values[cid] + "\n"
    final: list[str] = []
    used_insertions: set[str] = set()
    for idx, line in enumerate(out):
        stripped = line.rstrip("\r\n")
        cid_line = _line_claim(stripped, claims)
        if cid_line in before:
            for cid in before[cid_line]:
                final.append(render_missing(cid))
                used_insertions.add(cid)
        final.append(line)
        if cid_line in after:
            for cid in after[cid_line]:
                final.append(render_missing(cid))
                used_insertions.add(cid)
    for cid in missing_targets:
        if cid not in used_insertions:
            if unanchored:
                final.append(render_missing(cid))
                used_insertions.add(cid)
            else:
                harness_errors.append("missing_template_insert_failed")
    rebuilt = "".join(final)
    if c0_text and not c0_text.endswith("\n") and rebuilt.endswith("\n") and not missing_targets:
        rebuilt = rebuilt[:-1]
    audit = audit_row_lock(c0_text, rebuilt, claims, flagged_ids)
    audit["harness_errors"] = harness_errors
    audit["pass"] = bool(audit["pass"] and not harness_errors)
    return rebuilt, audit


def audit_row_lock(c0_text: str, rebuilt_text: str, claims: Sequence[Mapping[str, Any]], flagged_ids: Sequence[str]) -> dict[str, Any]:
    flagged = set(flagged_ids)
    before, before_counts = exact_claim_lines(c0_text, claims)
    after, after_counts = exact_claim_lines(rebuilt_text, claims)
    mismatches = []
    order_before = []
    order_after = []
    for line in c0_text.splitlines():
        cid = _line_claim(line, claims)
        if cid is not None and cid not in flagged:
            order_before.append(cid)
    for line in rebuilt_text.splitlines():
        cid = _line_claim(line, claims)
        if cid is not None and cid not in flagged:
            order_after.append(cid)
    for claim in claims:
        cid = str(claim["id"])
        if cid in flagged:
            continue
        if before.get(cid) != after.get(cid):
            mismatches.append(cid)
    duplicate_claim_lines = sum(1 for n in after_counts.values() if n > 1)
    duplicate_generated = duplicate_claim_lines - sum(1 for n in before_counts.values() if n > 1)
    nonclaim_equal = nonclaim_lines(c0_text, claims) == nonclaim_lines(rebuilt_text, claims)
    result = {
        "pass": not mismatches and order_before == order_after and duplicate_generated <= 0 and nonclaim_equal,
        "unflagged_mismatch_count": len(mismatches),
        "unflagged_checked_count": sum(1 for c in claims if str(c["id"]) not in flagged),
        "unflagged_order_equal": order_before == order_after,
        "duplicate_generated_count": max(0, duplicate_generated),
        "nonclaim_lines_equal": nonclaim_equal,
    }
    return result


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="JSON with c0_report, non-answer claims, flagged_ids, extracted_by_label, adopted")
    ap.add_argument("--out-report", type=Path, required=True)
    ap.add_argument("--out-audit", type=Path, required=True)
    args = ap.parse_args(argv)
    doc = json.loads(args.input.read_text(encoding="utf-8"))
    text, audit = rebuild_report(
        str(doc["c0_report"]), list(doc["claims"]), list(doc["flagged_ids"]),
        dict(doc.get("extracted_by_label") or {}), bool(doc.get("adopted")),
    )
    write_text(args.out_report, text)
    write_json(args.out_audit, audit)
    print(json.dumps(audit, ensure_ascii=False, indent=1))
    return 0 if audit.get("pass") else 1


if __name__ == "__main__":
    sys.exit(main())
