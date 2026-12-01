#!/usr/bin/env python3
"""Blind candidate selection for P-LLM.

This module is deliberately independent of the scorer.  Its pure selection API
receives c0 report text, c0 flagged ids, non-answer claim metadata, and sandbox
candidate outputs in memory; it performs no file IO and cannot open answer keys
or truth data.  Fixed string normalization only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pllm_common import NOT_FOUND, duplicate_row_labels, normalize_fixed, write_json  # noqa: E402


def extract_report_value(report_text: str, template_line: str) -> str | None:
    """Mechanically cut one non-empty single-line suffix by exact template prefix."""
    matches: list[str] = []
    for line in report_text.splitlines():
        if line.startswith(template_line):
            matches.append(line[len(template_line):])
    if len(matches) != 1:
        return None
    value = matches[0]
    if value == "" or "\n" in value or "\r" in value:
        return None
    return value


def denominator_rows(reports: Mapping[int, str], claims: Sequence[Mapping[str, Any]],
                     flagged_ids: Mapping[int, Sequence[str]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    duplicate_labels = duplicate_row_labels(claims)
    for rep in sorted(reports):
        flagged = set(flagged_ids.get(rep) or [])
        text = reports[rep]
        for claim in claims:
            cid = str(claim["id"])
            if cid in flagged or str(claim["label"]) in duplicate_labels:
                continue
            value = extract_report_value(text, str(claim["template_line"]))
            if value is None:
                continue
            rows.append({"rep": rep, "claim_id": cid, "label": str(claim["label"]), "c0_value": value})
    return rows


def candidate_value(result: Mapping[str, Any], rep: int, label: str) -> str | None:
    merged = result.get("merged")
    if not isinstance(merged, dict):
        return None
    value = merged.get(label)
    return value if isinstance(value, str) else None


def score_candidate(rows: Sequence[Mapping[str, Any]], by_rep: Mapping[int, Mapping[str, Any]]) -> dict[str, int]:
    numerator = 0
    for row in rows:
        result = by_rep.get(int(row["rep"]))
        value = candidate_value(result or {}, int(row["rep"]), str(row["label"])) if result else None
        if value is not None and value != NOT_FOUND and value.strip() != "" and normalize_fixed(value) == normalize_fixed(str(row["c0_value"])):
            numerator += 1
    return {"numerator": numerator, "denominator": len(rows)}


def select_candidate(reports: Mapping[int, str], claims: Sequence[Mapping[str, Any]],
                     flagged_ids: Mapping[int, Sequence[str]],
                     candidate_outputs: Mapping[int, Mapping[int, Mapping[str, Any]]],
                     tau: float) -> dict[str, Any]:
    """Select a candidate without answers, truth fields, scorer output, or file IO.

    candidate_outputs maps candidate index -> rep -> sandbox result.  Only
    results with ok=true are executable.  Ties use the lowest candidate index.
    """
    rows = denominator_rows(reports, claims, flagged_ids)
    scored: list[dict[str, Any]] = []
    for idx in sorted(candidate_outputs):
        by_rep = candidate_outputs[idx]
        executable = all(bool((by_rep.get(rep) or {}).get("ok")) for rep in sorted(reports))
        if not executable:
            scored.append({
                "candidate_index": idx,
                "executable": False,
                "numerator": 0,
                "denominator": len(rows),
                "rate": None,
            })
            continue
        sc = score_candidate(rows, by_rep)
        rate = (sc["numerator"] / sc["denominator"]) if sc["denominator"] else None
        scored.append({
            "candidate_index": idx,
            "executable": True,
            "numerator": sc["numerator"],
            "denominator": sc["denominator"],
            "rate": rate,
        })
    executable_rows = [r for r in scored if r["executable"]]
    if not executable_rows:
        return {
            "adopted": False,
            "reason": "no_executable_candidates",
            "selected_candidate_index": None,
            "selected_rate": None,
            "denominator": len(rows),
            "candidates": scored,
        }
    if not rows:
        return {
            "adopted": False,
            "reason": "denominator_zero",
            "selected_candidate_index": None,
            "selected_rate": None,
            "denominator": 0,
            "candidates": scored,
        }
    best_rate = max(float(r["rate"]) for r in executable_rows)
    best_idx = min(int(r["candidate_index"]) for r in executable_rows if float(r["rate"]) == best_rate)
    adopted = best_rate >= tau
    return {
        "adopted": adopted,
        "reason": "adopted" if adopted else "below_tau",
        "selected_candidate_index": best_idx if adopted else None,
        "best_candidate_index": best_idx,
        "selected_rate": best_rate if adopted else None,
        "best_rate": best_rate,
        "tau": tau,
        "denominator": len(rows),
        "candidates": scored,
    }


def load_selection_input(path: Path) -> dict[str, Any]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    required = {"reports", "claims", "flagged_ids", "candidate_outputs", "tau"}
    missing = sorted(required - set(doc))
    if missing:
        raise ValueError("selection input missing: " + ",".join(missing))
    reports = {int(k): str(v) for k, v in doc["reports"].items()}
    flagged = {int(k): list(v) for k, v in doc["flagged_ids"].items()}
    outputs = {
        int(ci): {int(r): res for r, res in reps.items()}
        for ci, reps in doc["candidate_outputs"].items()
    }
    return {
        "reports": reports,
        "claims": list(doc["claims"]),
        "flagged_ids": flagged,
        "candidate_outputs": outputs,
        "tau": float(doc["tau"]),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, required=True, help="JSON containing only c0 reports, flagged ids, non-answer claims, candidate outputs, tau")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    inp = load_selection_input(args.input)
    result = select_candidate(inp["reports"], inp["claims"], inp["flagged_ids"], inp["candidate_outputs"], inp["tau"])
    write_json(args.out, result)
    print(json.dumps({k: result.get(k) for k in ("adopted", "reason", "selected_candidate_index", "best_rate", "denominator")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
