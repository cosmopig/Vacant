#!/usr/bin/env python3
"""Post-hoc descriptive M2 row-locator analysis.

This is a post-hoc descriptive analysis; it covers one task family only; it
performs no statistical test; it does not claim superiority or inferiority;
upper-bound estimates are not measurements.  It is offline, uses no GPU, makes
no model or network calls, reruns no cells, and does not modify the runner,
formal analysis program, scorer, or frozen locator body.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
for path in (
    REPO,
    REPO / "ops" / "d2",
    REPO / "ops" / "redo" / "repair_materials",
    REPO / "ops" / "redo" / "analysis",
    HERE,
):
    s = str(path)
    if s not in sys.path:
        sys.path.insert(0, s)

import locator_offline_53ae85a as LO  # noqa: E402
from ops.redo.analysis import formal_analysis as FA  # noqa: E402

LO.REPO = REPO

WARNING = "事後描述性分析；只涵蓋單一任務族；不做檢定；不寫勝過／不如；上限估計不是實測。"
LOCATOR_SOURCE_COMMIT = "53ae85a5679f7003424f120d756890158b51e7d6"
LOCATOR_SOURCE_SHA256 = "0a0e2dc1fef2bb84e099dbc7872ef9887a5778a785de1cc8a6d2fa0fe3da0890"
WRONG_VERDICTS = {"wrong", "wrong_incomplete"}
EVAL_VERDICTS = {"correct", "wrong", "wrong_incomplete"}
NOT_LOCATABLE_REASONS = (
    "no_fetched_urls",
    "no_loadable_fetched_pages",
    "no_table_rows_in_fetched_pages",
    "no_label_matching_row",
    "ambiguous_label_rows",
)
SHAPE_CATEGORIES = (
    "format_equivalent_scorer_rejected",
    "answer_key_page_version_mismatch",
    "correct_value_not_in_fetched_pages",
    "same_row_other_column",
    "row_not_locatable_no_label_row",
    "row_not_locatable_ambiguous_rows",
    "other_mechanism",
)
EXPLICIT_APPS_GOALS_RE = re.compile(
    r"^\s*(\d+)\s+(?:apps|appearances)(?:\s*,\s*|\s+and\s+|\s+)\(?\s*(\d+)\s*\)?\s+goals\.?\s*$",
    flags=re.I,
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def write_json(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    path.write_bytes(data)
    return sha256_bytes(data)


def read_json_object(path: Path, label: str, errors: list[str]) -> dict[str, Any]:
    if not path.is_file():
        errors.append(f"missing_{label}")
        return {}
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        errors.append(f"malformed_{label}")
        return {}
    if not isinstance(obj, dict):
        errors.append(f"nonobject_{label}")
        return {}
    return obj


def scan_allowed_cells(
    roots: Sequence[Path],
    expected_sets: Sequence[str],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Scan only the inputs frozen for this analysis.

    This deliberately does not read final arm reports, runner logs, or c0/done.json.
    The cell shape is the minimal shape needed by formal_analysis.detector_rows.
    """
    errors: list[str] = []
    root_infos: list[dict[str, Any]] = []
    located: dict[tuple[str, int], tuple[Path, str, Path]] = {}
    expected_set_set = set(expected_sets)
    for root_in in roots:
        root = Path(root_in).expanduser().resolve()
        match = FA.FORMAL_ROOT_RE.fullmatch(root.name)
        if not match:
            errors.append("root_name_shape_error")
            continue
        host = match.group(1)
        root_infos.append({"root_name": root.name, "host": host})
        if not root.is_dir():
            errors.append("missing_root")
            continue
        cells_dir = root / "cells"
        if not cells_dir.is_dir():
            errors.append("missing_cells_directory")
            continue
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            rm = re.fullmatch(r"r(\d+)", rep_dir.name)
            if not rm:
                continue
            set_id = rep_dir.parent.name
            rep = int(rm.group(1))
            if set_id not in expected_set_set or rep not in FA.REPS:
                errors.append("unexpected_cell_in_wave_root")
                continue
            key = (set_id, rep)
            if key in located:
                errors.append("duplicate_cell_across_roots")
                continue
            located[key] = (root, host, rep_dir)

    cells: dict[tuple[str, int], dict[str, Any]] = {}
    for set_id in expected_sets:
        for rep in FA.REPS:
            key = (set_id, rep)
            if key not in located:
                errors.append("missing_assigned_cell")
                continue
            _root, host, rep_dir = located[key]
            c0_dir = rep_dir / "c0"
            cell_errors: list[str] = []
            c0_flags = read_json_object(c0_dir / "flags.json", "c0_flags_json", cell_errors)
            ldoc = read_json_object(rep_dir / "L" / "cell.json", "L_cell_json", cell_errors)
            report_path = c0_dir / "report.md"
            report_present = report_path.is_file()
            report_text = report_path.read_text(encoding="utf-8", errors="replace") if report_present else ""
            errors.extend(cell_errors)
            cells[key] = {
                "set": set_id,
                "rep": rep,
                "host": host,
                "root_name": rep_dir.parents[2].name,
                "c0": {
                    "flags": c0_flags,
                    "report_present": report_present,
                    "report_text": report_text,
                    "dir": c0_dir,
                },
                "arms": {"L": {"cell_doc": ldoc}},
                "harness_errors": cell_errors,
            }
    return {
        "cells": cells,
        "harness_errors": sorted(errors),
        "error_counts": dict(collections.Counter(errors)),
        "root_infos": root_infos,
    }


def score_c0_cells(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
    scorer_version: str,
) -> None:
    for (set_id, _rep), cell in cells.items():
        cell.setdefault("scores", {})[scorer_version] = {
            "c0": FA.score_report_text(cell["c0"]["report_text"], claims_by_set[set_id], scorer_version)
        }


def outcome_name(outcome: int | None) -> str:
    if outcome == LO.FAIL:
        return "fail"
    if outcome == LO.PASS:
        return "pass"
    return "not_locatable"


def answer_pair(claim: Mapping[str, Any]) -> tuple[int, int] | None:
    comp = (claim.get("answer") or {}).get("components") or {}
    try:
        return int(comp["apps"]), int(comp["goals"])
    except Exception:
        return None


def explicit_apps_goals_pair(value: str) -> tuple[int, int] | None:
    match = EXPLICIT_APPS_GOALS_RE.fullmatch(str(value or ""))
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def row_apps_goals_pair(row: LO.Row) -> tuple[int, int] | None:
    if len(row.cells) < 4:
        return None
    apps_txt = LO.norm_v1(row.cells[2])
    goals_txt = LO.norm_v1(row.cells[3])
    am = re.fullmatch(r"\d+", apps_txt)
    gm = re.fullmatch(r"\((\d+)\)", goals_txt)
    if not am or not gm:
        return None
    return int(am.group(0)), int(gm.group(1))


def unique_label_row(bundle: LO.PageBundle, claim: Mapping[str, Any]) -> tuple[LO.Row | None, list[LO.Row], int]:
    candidates = LO.label_matching_rows(bundle, claim)
    distinct_count = len({row.text for row in candidates})
    if candidates and distinct_count == 1:
        return candidates[0], candidates, distinct_count
    return None, candidates, distinct_count


def orthogonal_fields(claim: Mapping[str, Any], value: str | None, bundle: LO.PageBundle) -> dict[str, Any]:
    pair_answer = answer_pair(claim)
    pair_delivered = LO.parse_integer_pair_candidate(str(value)) if value is not None else None
    label_row, candidates, distinct_count = unique_label_row(bundle, claim)
    label_pair = row_apps_goals_pair(label_row) if label_row is not None else None
    all_pairs = {pair for row in bundle.rows for pair in [row_apps_goals_pair(row)] if pair is not None}
    return {
        "delivered_pair_parseable": pair_delivered is not None,
        "delivered_pair_equals_label_row_pair": bool(
            pair_delivered is not None and label_pair is not None and pair_delivered == label_pair
        ),
        "answer_pair_in_any_row_pair": bool(pair_answer is not None and pair_answer in all_pairs),
        "answer_pair_in_label_row_pair": bool(pair_answer is not None and label_pair is not None and pair_answer == label_pair),
        "label_candidate_rows": len(candidates),
        "label_distinct_row_texts": distinct_count,
    }


def classify_unmarked_wrong_row(
    claim: Mapping[str, Any],
    value: str | None,
    verdict: str,
    bundle: LO.PageBundle,
    scoped: Mapping[str, Any],
) -> str:
    pair_answer = answer_pair(claim)
    explicit_pair = explicit_apps_goals_pair(value or "")
    if explicit_pair is not None and pair_answer is not None and explicit_pair == pair_answer and verdict in WRONG_VERDICTS:
        return "format_equivalent_scorer_rejected"

    label_row, _candidates, _distinct_count = unique_label_row(bundle, claim)
    label_pair = row_apps_goals_pair(label_row) if label_row is not None else None
    if label_row is not None and label_pair is not None and pair_answer is not None and label_pair != pair_answer:
        return "answer_key_page_version_mismatch"

    all_pairs = {pair for row in bundle.rows for pair in [row_apps_goals_pair(row)] if pair is not None}
    if pair_answer is not None and pair_answer not in all_pairs:
        return "correct_value_not_in_fetched_pages"

    pair_delivered = LO.parse_integer_pair_candidate(str(value)) if value is not None else None
    if scoped.get("outcome") == LO.PASS and pair_delivered is not None and pair_delivered != label_pair:
        return "same_row_other_column"

    if scoped.get("outcome") is None and scoped.get("reason") == "not_locatable_no_label_row":
        return "row_not_locatable_no_label_row"
    if scoped.get("outcome") is None and scoped.get("reason") == "not_locatable_ambiguous_rows":
        return "row_not_locatable_ambiguous_rows"
    return "other_mechanism"


def load_cell_page_bundle(cell: Mapping[str, Any]) -> tuple[LO.PageBundle, dict[str, Any]]:
    c0_dir = Path(cell["c0"]["dir"])
    flags = cell["c0"]["flags"]
    meta: dict[str, Any] = {
        "recorder_open_error": False,
        "egress_read_error": False,
        "page_bundle_load_error": False,
    }
    rec = None
    try:
        rec = LO.FB.open_recorder(c0_dir / "snapshot" / "vh", c0_dir / "snapshot" / "ws")
    except Exception:
        meta["recorder_open_error"] = True
        rec = None
    fetched_urls = list(flags.get("fetched_urls") or [])
    if not fetched_urls and rec is not None:
        try:
            fetched_urls = LO.FB.egress_fetched_urls(rec)
        except Exception:
            meta["egress_read_error"] = True
            fetched_urls = []
    try:
        bundle = LO.load_page_bundle(fetched_urls, c0_dir / "site_frozen", rec)
    except Exception:
        meta["page_bundle_load_error"] = True
        bundle = LO.load_page_bundle(fetched_urls, c0_dir / "site_frozen", None)
    meta.update(
        {
            "fetched_url_count": bundle.fetched_url_count,
            "loaded_pages": len(bundle.pages),
            "table_rows": len(bundle.rows),
            "frozen_pages": bundle.frozen_pages,
            "egress_fallback_pages": bundle.egress_fallback_pages,
            "missing_pages": bundle.missing_pages,
        }
    )
    return bundle, meta


def not_locatable_reason(bundle: LO.PageBundle, scoped: Mapping[str, Any]) -> str:
    if bundle.fetched_url_count == 0:
        return "no_fetched_urls"
    if not bundle.pages:
        return "no_loadable_fetched_pages"
    if not bundle.rows:
        return "no_table_rows_in_fetched_pages"
    if scoped.get("reason") == "not_locatable_ambiguous_rows":
        return "ambiguous_label_rows"
    return "no_label_matching_row"


def m2_flag(m1_flag: bool, scoped_outcome: int | None) -> bool:
    return bool(m1_flag or scoped_outcome == LO.FAIL)


def rate(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 6)


def fraction(num: int, den: int) -> dict[str, Any]:
    return {"num": num, "den": den, "rate": rate(num, den)}


def compute_upper_bounds(
    report_summaries: Sequence[Mapping[str, Any]],
    *,
    baseline_full_correct: int,
    total_reports: int,
    w_new: int,
    c_new_fp: int,
) -> dict[str, Any]:
    potentially_added = sum(
        1
        for rep in report_summaries
        if int(rep["m1_missed_wrong_rows"]) > 0 and int(rep["m1_missed_wrong_rows"]) == int(rep["w_new_rows"])
    )
    fp_reports = [rep for rep in report_summaries if bool(rep["has_correct_fp"])]
    at_risk_baseline_reports = sum(1 for rep in fp_reports if not bool(rep["has_m1_unflagged_noncorrect"]))
    max_possible_loss = min(baseline_full_correct, at_risk_baseline_reports)
    return {
        "line_level": {
            "w_new": w_new,
            "c_new_fp": c_new_fp,
            "best_additional_repaired_rows_upper_bound": w_new,
            "worst_net_correct_row_change_upper_bound": w_new - c_new_fp,
        },
        "whole_report": {
            "baseline_full_correct": baseline_full_correct,
            "total_reports": total_reports,
            "potentially_added_full_correct_reports_upper_bound": potentially_added,
            "best_full_correct_upper_bound": min(total_reports, baseline_full_correct + potentially_added),
            "reports_with_new_correct_false_positive": len(fp_reports),
            "at_risk_baseline_reports_after_row_lock_exclusion": at_risk_baseline_reports,
            "max_possible_full_correct_loss_upper_bound": max_possible_loss,
            "worst_full_correct_lower_bound": baseline_full_correct - max_possible_loss,
        },
    }


def aggregate_enriched_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    baseline_full_correct: int,
    total_reports: int,
) -> dict[str, Any]:
    wrong_rows = [r for r in rows if r["verdict"] in WRONG_VERDICTS]
    correct_rows = [r for r in rows if r["verdict"] == "correct"]
    parse_rows = [r for r in rows if r["filled"] and r["verdict"] == "parse_error"]
    blank_rows = [r for r in rows if not r["filled"]]
    m1_missed_wrong = [r for r in wrong_rows if not r["m1_flag"]]
    w_new_rows = [r for r in m1_missed_wrong if r["scoped_outcome"] == "fail"]
    c_new_fp_rows = [r for r in correct_rows if not r["m1_flag"] and r["scoped_outcome"] == "fail"]
    m2_unmarked_wrong = [r for r in wrong_rows if not r["m2_flag"]]

    shape_counts: collections.Counter[str] = collections.Counter(str(r.get("shape_category")) for r in m2_unmarked_wrong)
    shape_by_verdict: dict[str, collections.Counter[str]] = {
        cat: collections.Counter() for cat in SHAPE_CATEGORIES
    }
    for row in m2_unmarked_wrong:
        shape_by_verdict[str(row.get("shape_category"))][str(row["verdict"])] += 1

    not_locatable_rows = [
        r for r in rows
        if r["verdict"] in EVAL_VERDICTS and r["scoped_outcome"] == "not_locatable"
    ]
    reason_counts: dict[str, collections.Counter[str]] = {
        reason: collections.Counter() for reason in NOT_LOCATABLE_REASONS
    }
    for row in not_locatable_rows:
        reason = str(row.get("not_locatable_reason"))
        group = "correct" if row["verdict"] == "correct" else "wrong"
        reason_counts.setdefault(reason, collections.Counter())
        reason_counts[reason]["total"] += 1
        reason_counts[reason][group] += 1
        if row["verdict"] == "wrong":
            reason_counts[reason]["wrong_strict_detail"] += 1
        elif row["verdict"] == "wrong_incomplete":
            reason_counts[reason]["wrong_incomplete_detail"] += 1

    reports: dict[tuple[str, int], list[Mapping[str, Any]]] = collections.defaultdict(list)
    for row in rows:
        reports[(str(row["set"]), int(row["rep"]))].append(row)
    report_summaries = []
    for (set_id, rep), report_rows in sorted(reports.items()):
        report_summaries.append(
            {
                "set": set_id,
                "rep": rep,
                "m1_missed_wrong_rows": sum(1 for r in report_rows if r["verdict"] in WRONG_VERDICTS and not r["m1_flag"]),
                "w_new_rows": sum(
                    1
                    for r in report_rows
                    if r["verdict"] in WRONG_VERDICTS and not r["m1_flag"] and r["scoped_outcome"] == "fail"
                ),
                "has_correct_fp": any(
                    r["verdict"] == "correct" and not r["m1_flag"] and r["scoped_outcome"] == "fail" for r in report_rows
                ),
                "has_m1_unflagged_noncorrect": any(
                    ((r["verdict"] in WRONG_VERDICTS) or (r["filled"] and r["verdict"] == "parse_error") or not r["filled"])
                    and not r["m1_flag"]
                    for r in report_rows
                ),
            }
        )
    upper = compute_upper_bounds(
        report_summaries,
        baseline_full_correct=baseline_full_correct,
        total_reports=total_reports,
        w_new=len(w_new_rows),
        c_new_fp=len(c_new_fp_rows),
    )

    other = [r for r in m2_unmarked_wrong if r.get("shape_category") == "other_mechanism"]
    other_mechanical = {
        "rows": len(other),
        "wrong_incomplete_rows": sum(1 for r in other if r["verdict"] == "wrong_incomplete"),
        "delivered_pair_parseable_rows": sum(1 for r in other if (r.get("orthogonal") or {}).get("delivered_pair_parseable")),
        "scoped_pass_rows": sum(1 for r in other if r["scoped_outcome"] == "pass"),
        "scoped_not_locatable_rows": sum(1 for r in other if r["scoped_outcome"] == "not_locatable"),
    }

    return {
        "line_counts": {
            "rows_total": len(rows),
            "filled_rows": sum(1 for r in rows if r["filled"]),
            "correct_rows": len(correct_rows),
            "wrong_rows": len(wrong_rows),
            "wrong_strict_rows": sum(1 for r in rows if r["verdict"] == "wrong"),
            "wrong_incomplete_rows": sum(1 for r in rows if r["verdict"] == "wrong_incomplete"),
            "parse_error_rows": len(parse_rows),
            "blank_rows": len(blank_rows),
        },
        "m1": {
            "wrong_rows_flagged": sum(1 for r in wrong_rows if r["m1_flag"]),
            "wrong_rows_missed": len(m1_missed_wrong),
            "wrong_rows_missed_fraction_of_wrong": fraction(len(m1_missed_wrong), len(wrong_rows)),
            "correct_rows_flagged": sum(1 for r in correct_rows if r["m1_flag"]),
            "correct_rows_unflagged": sum(1 for r in correct_rows if not r["m1_flag"]),
        },
        "m2_increment": {
            "newly_flagged_m1_missed_wrong_rows": len(w_new_rows),
            "newly_flagged_m1_missed_wrong_fraction": fraction(len(w_new_rows), len(m1_missed_wrong)),
            "m1_missed_wrong_scoped_pass_rows": sum(1 for r in m1_missed_wrong if r["scoped_outcome"] == "pass"),
            "m1_missed_wrong_not_locatable_rows": sum(1 for r in m1_missed_wrong if r["scoped_outcome"] == "not_locatable"),
            "new_false_positive_correct_rows": len(c_new_fp_rows),
            "new_false_positive_correct_fraction_of_correct": fraction(len(c_new_fp_rows), len(correct_rows)),
            "new_flags_on_parse_error_rows": sum(
                1 for r in parse_rows if not r["m1_flag"] and r["scoped_outcome"] == "fail"
            ),
            "m2_unmarked_wrong_rows": len(m2_unmarked_wrong),
        },
        "not_locatable": {
            "total_correct_or_wrong_rows": len(not_locatable_rows),
            "fraction_of_correct_or_wrong_rows": fraction(len(not_locatable_rows), len(correct_rows) + len(wrong_rows)),
            "by_reason": {
                reason: dict(sorted(counts.items()))
                for reason, counts in sorted(reason_counts.items())
                if counts
            },
        },
        "m2_unmarked_wrong_shape_counts": {
            cat: int(shape_counts.get(cat, 0)) for cat in SHAPE_CATEGORIES
        },
        "m2_unmarked_wrong_shape_by_verdict": {
            cat: dict(sorted(shape_by_verdict[cat].items()))
            for cat in SHAPE_CATEGORIES
            if shape_by_verdict[cat]
        },
        "other_mechanism_mechanical_counts": other_mechanical,
        "upper_bounds_not_measurements": upper,
    }


def analyze_batch(
    *,
    batch_id: str,
    roots: Sequence[Path],
    manifest_path: Path,
    baseline_full_correct: int,
    total_reports: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", batch_id):
        raise ValueError("batch_id must be alphanumeric/dash/underscore only")
    expected_sets, claims_by_set, manifest = FA.load_manifest(manifest_path)
    expected_report_count = len(expected_sets) * len(FA.REPS)
    if expected_report_count != total_reports:
        raise ValueError("baseline total_reports does not match manifest sets times reps")
    scan = scan_allowed_cells(roots, expected_sets, claims_by_set)
    if scan["harness_errors"]:
        raise RuntimeError("input completeness failure: " + json.dumps(scan["error_counts"], sort_keys=True))
    cells = scan["cells"]
    score_c0_cells(cells, claims_by_set, FA.PRIMARY_SCORER)
    detector_row_list, detector_integrity = FA.detector_rows(cells, claims_by_set, FA.PRIMARY_SCORER)

    claim_lookup = {
        (set_id, str(claim["id"])): claim
        for set_id, claims in claims_by_set.items()
        for claim in claims
    }
    bundles: dict[tuple[str, int], LO.PageBundle] = {}
    bundle_meta: dict[tuple[str, int], dict[str, Any]] = {}
    enriched: list[dict[str, Any]] = []
    private_rows: list[dict[str, Any]] = []
    for drow in detector_row_list:
        key = (str(drow["set"]), int(drow["rep"]))
        cell = cells[key]
        if key not in bundles:
            bundles[key], bundle_meta[key] = load_cell_page_bundle(cell)
        bundle = bundles[key]
        cid = str(drow["claim_id"])
        claim = claim_lookup[(key[0], cid)]
        score_row = cell["scores"][FA.PRIMARY_SCORER]["c0"]["rows"][cid]
        value = score_row.get("_value")
        filled = bool(score_row["filled"])
        if filled:
            scoped = LO.scoped_row_outcome(bundle, claim, str(value))
        else:
            scoped = {"outcome": None, "reason": "no_filled_value", "candidate_rows": 0, "diag": {}}
        orth = orthogonal_fields(claim, str(value) if value is not None else None, bundle)
        flag_m2 = m2_flag(bool(drow["m1_flag"]), scoped.get("outcome"))
        nl_reason = not_locatable_reason(bundle, scoped) if scoped.get("outcome") is None else None
        row = {
            "set": key[0],
            "rep": key[1],
            "host": str(drow["host"]),
            "claim_id": cid,
            "filled": filled,
            "verdict": drow["verdict"] if filled else None,
            "m1_flag": bool(drow["m1_flag"]),
            "scoped_outcome": outcome_name(scoped.get("outcome")),
            "scoped_reason": str(scoped.get("reason") or ""),
            "scoped_candidate_rows": int(scoped.get("candidate_rows") or 0),
            "not_locatable_reason": nl_reason,
            "m2_flag": flag_m2,
            "orthogonal": orth,
        }
        if row["verdict"] in WRONG_VERDICTS and not flag_m2:
            row["shape_category"] = classify_unmarked_wrong_row(claim, str(value) if value is not None else None, str(row["verdict"]), bundle, scoped)
        else:
            row["shape_category"] = None
        enriched.append(row)
        private_rows.append(
            {
                "batch": batch_id,
                "set": key[0],
                "rep": key[1],
                "host": row["host"],
                "claim_id": cid,
                "filled": filled,
                "verdict": row["verdict"],
                "m1_flag": row["m1_flag"],
                "m2_flag": row["m2_flag"],
                "scoped_outcome": row["scoped_outcome"],
                "scoped_reason": row["scoped_reason"],
                "not_locatable_reason": row["not_locatable_reason"],
                "shape_category": row["shape_category"],
                "orthogonal": orth,
            }
        )

    aggregate = aggregate_enriched_rows(
        enriched,
        baseline_full_correct=baseline_full_correct,
        total_reports=total_reports,
    )
    page_integrity = {
        "cells": len(cells),
        "empty_fetched_url_cells_before_egress_fallback": sum(
            1 for cell in cells.values() if not list(cell["c0"]["flags"].get("fetched_urls") or [])
        ),
        "recorder_open_errors": sum(1 for meta in bundle_meta.values() if meta["recorder_open_error"]),
        "egress_read_errors": sum(1 for meta in bundle_meta.values() if meta["egress_read_error"]),
        "page_bundle_load_errors": sum(1 for meta in bundle_meta.values() if meta["page_bundle_load_error"]),
        "fetched_url_count_total": sum(int(meta["fetched_url_count"]) for meta in bundle_meta.values()),
        "loaded_pages_total": sum(int(meta["loaded_pages"]) for meta in bundle_meta.values()),
        "table_rows_total": sum(int(meta["table_rows"]) for meta in bundle_meta.values()),
        "frozen_pages_total": sum(int(meta["frozen_pages"]) for meta in bundle_meta.values()),
        "egress_fallback_pages_total": sum(int(meta["egress_fallback_pages"]) for meta in bundle_meta.values()),
        "missing_pages_total": sum(int(meta["missing_pages"]) for meta in bundle_meta.values()),
    }
    result = {
        "warning": WARNING,
        "batch": batch_id,
        "input_spec": {
            "analysis_type": "posthoc_descriptive_offline",
            "single_task_family": "football integer_pair table rows",
            "roots_count": len(roots),
            "root_names_sha256": sha256_bytes("\n".join(sorted(Path(r).name for r in roots)).encode("utf-8")),
            "manifest_sha256": sha256_file(manifest_path),
            "manifest_answer_key_version": manifest.get("answer_key_version"),
            "locator_source_commit": LOCATOR_SOURCE_COMMIT,
            "locator_source_sha256_before_header": LOCATOR_SOURCE_SHA256,
            "scorer_version": FA.PRIMARY_SCORER,
            "m2_rule": "M1 OR SCOPED_ROW_FAIL; not_locatable adds no flag",
        },
        "integrity": {
            "input_error_counts": scan["error_counts"],
            "detector_integrity": detector_integrity,
            "page_pool": page_integrity,
        },
        **aggregate,
    }
    return result, private_rows


def write_private_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode("utf-8")
    path.write_bytes(data)
    return {"sha256": sha256_bytes(data), "bytes": len(data), "rows": len(rows)}


def render_batch_markdown(result: Mapping[str, Any]) -> str:
    lc = result["line_counts"]
    m1 = result["m1"]
    inc = result["m2_increment"]
    upper = result["upper_bounds_not_measurements"]
    lines = [
        f"## {result['batch']}",
        "",
        "### 1. M2 新增旗標與 not_locatable",
        "",
        "| 項 | 數 | 比例 |",
        "|---|---:|---:|",
        f"| 錯行總數（wrong＋wrong_incomplete） | {lc['wrong_rows']} | — |",
        f"| M1 漏掉的錯行 | {m1['wrong_rows_missed']} | {m1['wrong_rows_missed_fraction_of_wrong']['rate']} |",
        f"| M2 新標出的 M1 漏錯行 | {inc['newly_flagged_m1_missed_wrong_rows']} | {inc['newly_flagged_m1_missed_wrong_fraction']['rate']} |",
        f"| M2 新增旗標落在正確行（誤標） | {inc['new_false_positive_correct_rows']} | {inc['new_false_positive_correct_fraction_of_correct']['rate']} |",
        f"| correct／wrong 行中 not_locatable | {result['not_locatable']['total_correct_or_wrong_rows']} | {result['not_locatable']['fraction_of_correct_or_wrong_rows']['rate']} |",
        "",
        "not_locatable 原因（total／correct／wrong；wrong 欄含 wrong_incomplete）：",
        "",
        "| 原因 | total | correct | wrong |",
        "|---|---:|---:|---:|",
    ]
    for reason, counts in result["not_locatable"]["by_reason"].items():
        lines.append(
            f"| `{reason}` | {counts.get('total', 0)} | {counts.get('correct', 0)} | {counts.get('wrong', 0)} |"
        )
    lines.extend([
        "",
        "### 2. M2 仍未標出的錯行形狀",
        "",
        "| 類別 | 行數 |",
        "|---|---:|",
    ])
    for cat in SHAPE_CATEGORIES:
        lines.append(f"| `{cat}` | {result['m2_unmarked_wrong_shape_counts'].get(cat, 0)} |")
    other = result["other_mechanism_mechanical_counts"]
    lines.extend([
        "",
        "`other_mechanism` 的機械分解（不是新主類別）："
        f"wrong_incomplete {other['wrong_incomplete_rows']}、交付配對可解析 {other['delivered_pair_parseable_rows']}、"
        f"SCOPED_ROW pass {other['scoped_pass_rows']}、not_locatable {other['scoped_not_locatable_rows']}。"
        "若 wrong_incomplete 佔多數，其機制是列定位器只做列內包含性查核，不做成分完整性查核。",
        "",
        "### 3. 判斷用數字表（上限估計，不是實測）",
        "",
        "| 項 | 數 |",
        "|---|---:|",
        f"| 行層級最好界：最多多修行 | {upper['line_level']['best_additional_repaired_rows_upper_bound']} |",
        f"| 行層級最壞界：正確行淨變化 | {upper['line_level']['worst_net_correct_row_change_upper_bound']} |",
        f"| baseline 整份全對 | {upper['whole_report']['baseline_full_correct']}／{upper['whole_report']['total_reports']} |",
        f"| 整份全對最好上限 | {upper['whole_report']['best_full_correct_upper_bound']}／{upper['whole_report']['total_reports']} |",
        f"| 可能新增修復的報告份數（寬鬆上界） | {upper['whole_report']['potentially_added_full_correct_reports_upper_bound']} |",
        f"| 含新增正確行誤標的報告份數 | {upper['whole_report']['reports_with_new_correct_false_positive']} |",
        f"| 最壞情況最大可能掉份數 | {upper['whole_report']['max_possible_full_correct_loss_upper_bound']} |",
        f"| 整份全對最壞下界 | {upper['whole_report']['worst_full_correct_lower_bound']}／{upper['whole_report']['total_reports']} |",
        "",
    ])
    return "\n".join(lines)


def render_markdown(results: Sequence[Mapping[str, Any]], private_meta: Mapping[str, Mapping[str, Any]]) -> str:
    lines = [
        "# 列定位判定器 M2 事後描述性分析結果（2026-11-30）",
        "",
        f"**{WARNING}**",
        "",
        "本檔只含計數與比例；不含答案值、實體名、頁名、題目文字或私有路徑。兩批分開報告，不合併。",
        "SCOPED_ROW 本體逐位元凍結；M2 只是 `M1 OR SCOPED_ROW_FAIL` 的機械合成，`not_locatable` 不加旗。",
        "",
    ]
    for result in results:
        lines.append(render_batch_markdown(result))
    lines.extend(["## 私有逐行明細存證", "", "| 批 | rows | bytes | sha256 |", "|---|---:|---:|---|"])
    for batch, meta in sorted(private_meta.items()):
        lines.append(f"| {batch} | {meta['rows']} | {meta['bytes']} | `{meta['sha256']}` |")
    lines.append("")
    return "\n".join(lines)


def expand_roots(patterns: Sequence[str]) -> list[Path]:
    roots: list[Path] = []
    for pattern in patterns:
        roots.extend(Path(p) for p in sorted(glob.glob(pattern)))
    return roots


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-id", action="append", required=True)
    parser.add_argument("--root-glob", action="append", required=True)
    parser.add_argument("--manifest", action="append", required=True)
    parser.add_argument("--baseline-full-correct", action="append", required=True, type=int)
    parser.add_argument("--baseline-total-reports", action="append", required=True, type=int)
    parser.add_argument("--private-out-dir", required=True, type=Path)
    parser.add_argument("--public-out-dir", required=True, type=Path)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    counts = {
        len(args.batch_id),
        len(args.root_glob),
        len(args.manifest),
        len(args.baseline_full_correct),
        len(args.baseline_total_reports),
    }
    if len(counts) != 1:
        raise SystemExit("repeatable batch arguments must have equal counts")
    results: list[dict[str, Any]] = []
    private_meta: dict[str, dict[str, Any]] = {}
    for batch_id, root_pattern, manifest_s, baseline, total in zip(
        args.batch_id,
        args.root_glob,
        args.manifest,
        args.baseline_full_correct,
        args.baseline_total_reports,
    ):
        roots = expand_roots([root_pattern])
        if not roots:
            raise SystemExit(f"no roots matched for batch {batch_id}")
        result, private_rows = analyze_batch(
            batch_id=batch_id,
            roots=roots,
            manifest_path=Path(manifest_s).expanduser().resolve(),
            baseline_full_correct=baseline,
            total_reports=total,
        )
        meta = write_private_rows(args.private_out_dir / f"{batch_id}_private_rows.jsonl", private_rows)
        result["private_rows_file"] = dict(meta)
        write_json(args.public_out_dir / f"{batch_id}_m2.json", result)
        results.append(result)
        private_meta[batch_id] = meta
    combined = {
        "warning": WARNING,
        "batches": {result["batch"]: result for result in results},
        "private_rows_files": private_meta,
    }
    write_json(args.public_out_dir / "m2_results.json", combined)
    md = render_markdown(results, private_meta)
    out = args.public_out_dir / "M2_RESULTS.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    stdout_summary = {
        "warning": WARNING,
        "batches": {result["batch"]: {
            "m1_missed_wrong": result["m1"]["wrong_rows_missed"],
            "m2_newly_flagged_missed_wrong": result["m2_increment"]["newly_flagged_m1_missed_wrong_rows"],
            "m2_new_correct_false_positive": result["m2_increment"]["new_false_positive_correct_rows"],
            "not_locatable": result["not_locatable"]["total_correct_or_wrong_rows"],
        } for result in results},
    }
    print(json.dumps(stdout_summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
