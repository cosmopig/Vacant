#!/usr/bin/env python3
"""Post-hoc review-load description for the formal local-repair batch.

This is a post-hoc descriptive analysis of one task family only.  It performs
no statistical test and must not be read as evidence that automated review can
replace a human.  The implementation reuses the frozen formal-batch parser and
scorer; it never reruns a cell, calls a model, or uses the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import types
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

SCHEMA = "vacant.repair.posthoc_review_load/1"
RULES_VERSION = "v1"
SCOPE_STATEMENT = "這是事後描述性分析；只涵蓋單一任務族；不做檢定，也不下「可取代人工」的結論。"
PRIMARY_SCORER = "v2.1"
ADJUDICABLE_VERDICTS = {"correct", "wrong", "wrong_incomplete"}
WRONG_VERDICTS = {"wrong", "wrong_incomplete"}
FORMAL_ANALYSIS_SHA256 = "a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3"
SCORER_SHA256 = "3b796b3a0515833d275406752355b4e71d5cf59b634f9102c61392fdf46712ce"
EXPT_FEEDBACK_SHA256 = "8cec6ac8f6cdae2ea8ec94daf38eae2a53096f51b0b85cada6c7799c4bc1d3d4"
EXPECTED_C0 = {
    "review_ratio": {"num": 480, "den": 2462},
    "covered_wrong_ratio": {"num": 460, "den": 480},
    "unflagged_wrong_ratio": {"num": 20, "den": 1982},
}


class ReviewLoadError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def load_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ReviewLoadError(f"json input is not an object: {path.name}")
    return obj


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_repo_root(start: Path) -> Path:
    for candidate in (start, *start.parents):
        if (candidate / "ops" / "redo" / "analysis" / "formal_analysis.py").is_file():
            return candidate
    raise ReviewLoadError("cannot locate repository root containing ops/redo/analysis/formal_analysis.py")


def _git_show(repo: Path, spec: str) -> bytes:
    try:
        return subprocess.check_output(["git", "-C", str(repo), "show", spec], stderr=subprocess.DEVNULL)
    except Exception as exc:
        raise ReviewLoadError(f"cannot read frozen git object {spec}") from exc


def load_frozen_expt_feedback(repo: Path):
    visible = repo / "ops" / "d2" / "expT_feedback.py"
    if visible.is_file():
        blob = visible.read_bytes()
    else:
        blob = _git_show(repo, "HEAD:ops/d2/expT_feedback.py")
    digest = sha256_bytes(blob)
    if digest != EXPT_FEEDBACK_SHA256:
        raise ReviewLoadError("frozen expT_feedback.py sha256 mismatch")
    existing = sys.modules.get("expT_feedback")
    if existing is not None:
        return existing, digest
    module = types.ModuleType("expT_feedback")
    module.__file__ = str(visible)
    module.__package__ = ""
    sys.modules["expT_feedback"] = module
    exec(compile(blob, module.__file__, "exec"), module.__dict__)
    return module, digest


def load_formal_analysis(repo: Path | None = None):
    repo = repo or find_repo_root(Path(__file__).resolve())
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    _fb, feedback_sha = load_frozen_expt_feedback(repo)
    try:
        from ops.redo.analysis import formal_analysis as fa
    except Exception as exc:
        raise ReviewLoadError(f"cannot import frozen formal_analysis.py: {type(exc).__name__}") from exc
    fa_path = repo / "ops" / "redo" / "analysis" / "formal_analysis.py"
    scorer_path = repo / "ops" / "redo" / "repair_materials" / "scorer_v2.py"
    fa_sha = sha256_file(fa_path)
    scorer_sha = sha256_file(scorer_path)
    if fa_sha != FORMAL_ANALYSIS_SHA256:
        raise ReviewLoadError("frozen formal_analysis.py sha256 mismatch")
    if scorer_sha != SCORER_SHA256:
        raise ReviewLoadError("frozen scorer_v2.py sha256 mismatch")
    hashes = {
        "formal_analysis_py_sha256": fa_sha,
        "scorer_v2_py_sha256": scorer_sha,
        "expT_feedback_py_sha256": feedback_sha,
    }
    return fa, hashes, repo


def frac(num: int, den: int) -> dict[str, Any]:
    return {"num": int(num), "den": int(den), "rate": (None if den == 0 else num / den)}


def flagged(row: Mapping[str, Any]) -> bool:
    return bool(row.get("m1_flag"))


def adjudicable(row: Mapping[str, Any]) -> bool:
    return bool(row.get("filled")) and row.get("verdict") in ADJUDICABLE_VERDICTS


def wrong_row(row: Mapping[str, Any]) -> bool:
    return adjudicable(row) and row.get("verdict") in WRONG_VERDICTS


def summarize_line_level(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    adj = [r for r in rows if adjudicable(r)]
    wrong = [r for r in adj if wrong_row(r)]
    correct = [r for r in adj if r.get("verdict") == "correct"]
    flagged_adj = [r for r in adj if flagged(r)]
    flagged_wrong = [r for r in wrong if flagged(r)]
    unflagged_adj = [r for r in adj if not flagged(r)]
    unflagged_wrong = [r for r in wrong if not flagged(r)]
    blank_rows = [r for r in rows if not r.get("filled")]
    blank_flagged = [r for r in blank_rows if flagged(r)]
    blank_unflagged = [r for r in blank_rows if not flagged(r)]
    filled_flagged = [r for r in rows if r.get("filled") and flagged(r)]
    parse_error_rows = [r for r in rows if r.get("filled") and r.get("verdict") == "parse_error"]

    def split_part(part_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        covered = sum(1 for r in part_rows if wrong_row(r))
        return {
            "review_rows": len(part_rows),
            "covered_wrong_rows": covered,
            "covered_wrong_share_of_all_wrong": frac(covered, len(wrong)),
            "correct_rows": sum(1 for r in part_rows if adjudicable(r) and r.get("verdict") == "correct"),
            "wrong_rows": sum(1 for r in part_rows if wrong_row(r)),
            "parse_error_rows": sum(1 for r in part_rows if r.get("filled") and r.get("verdict") == "parse_error"),
        }

    return {
        "rows_total": len(rows),
        "filled_rows": sum(1 for r in rows if r.get("filled")),
        "blank_rows": len(blank_rows),
        "parse_error_rows_excluded": len(parse_error_rows),
        "adjudicable_rows": len(adj),
        "correct_rows": len(correct),
        "wrong_rows": len(wrong),
        "flagged_rows_total_including_blank_and_parse_error": sum(1 for r in rows if flagged(r)),
        "flagged_adjudicable_rows": len(flagged_adj),
        "flagged_wrong_rows": len(flagged_wrong),
        "unflagged_adjudicable_rows": len(unflagged_adj),
        "unflagged_wrong_rows": len(unflagged_wrong),
        "review_ratio": frac(len(flagged_adj), len(adj)),
        "covered_wrong_ratio": frac(len(flagged_wrong), len(wrong)),
        "unflagged_wrong_ratio": frac(len(unflagged_wrong), len(unflagged_adj)),
        "blank_split": {
            "blank_rows_total": len(blank_rows),
            "blank_rows_flagged": len(blank_flagged),
            "blank_rows_unflagged": len(blank_unflagged),
            "blank_caused": split_part(blank_flagged),
            "filled_suspicious_caused": split_part(filled_flagged),
        },
    }


def summarize_documents(
    rows: Sequence[Mapping[str, Any]],
    full_correct_by_key: Mapping[tuple[str, int], bool],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_key: dict[tuple[str, int], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_key[(str(row["set"]), int(row["rep"]))].append(row)

    counts = {
        "no_flag_full_correct": 0,
        "no_flag_with_error": 0,
        "flagged_full_correct": 0,
        "flagged_with_error": 0,
    }
    blank_only = filled_only = both = 0
    details: list[dict[str, Any]] = []
    for key in sorted(by_key):
        part = by_key[key]
        any_flag = any(flagged(r) for r in part)
        any_blank_flag = any(flagged(r) and not r.get("filled") for r in part)
        any_filled_flag = any(flagged(r) and r.get("filled") for r in part)
        full_correct = bool(full_correct_by_key[key])
        if any_flag and full_correct:
            counts["flagged_full_correct"] += 1
        elif any_flag:
            counts["flagged_with_error"] += 1
        elif full_correct:
            counts["no_flag_full_correct"] += 1
        else:
            counts["no_flag_with_error"] += 1
        if any_flag:
            if any_blank_flag and any_filled_flag:
                both += 1
                blank_class = "both"
            elif any_blank_flag:
                blank_only += 1
                blank_class = "blank_only"
            else:
                filled_only += 1
                blank_class = "filled_suspicious_only"
        else:
            blank_class = "no_flags"
        details.append({
            "set": key[0],
            "rep": key[1],
            "any_flagged": any_flag,
            "flagged_rows": sum(1 for r in part if flagged(r)),
            "blank_flagged_rows": sum(1 for r in part if flagged(r) and not r.get("filled")),
            "filled_flagged_rows": sum(1 for r in part if flagged(r) and r.get("filled")),
            "full_correct": full_correct,
            "with_error": not full_correct,
            "flag_blank_class": blank_class,
        })

    total = len(by_key)
    flagged_docs = counts["flagged_full_correct"] + counts["flagged_with_error"]
    no_flag_docs = counts["no_flag_full_correct"] + counts["no_flag_with_error"]
    error_docs = counts["no_flag_with_error"] + counts["flagged_with_error"]
    missed_error = counts["no_flag_with_error"]
    summary = {
        "documents_total": total,
        "four_cells": {
            "no_flag": {
                "full_correct": counts["no_flag_full_correct"],
                "with_error": counts["no_flag_with_error"],
                "total": no_flag_docs,
            },
            "flagged": {
                "full_correct": counts["flagged_full_correct"],
                "with_error": counts["flagged_with_error"],
                "total": flagged_docs,
            },
        },
        "reviewed_documents_ratio": frac(flagged_docs, total),
        "missed_error_documents": missed_error,
        "error_documents_total": error_docs,
        "missed_error_share_of_error_documents": frac(missed_error, error_docs),
        "flagged_blank_classification": {
            "blank_only": blank_only,
            "filled_suspicious_only": filled_only,
            "both": both,
            "any_filled_suspicious": filled_only + both,
        },
    }
    return summary, details


def parameterized_root_shape_and_host(root: Path) -> tuple[str, str]:
    m = re.search(r"(?:^|_)(1003|1004)$", root.name)
    if not m:
        raise ValueError(f"root basename does not end in host _1003 or _1004: {root.name}")
    return "parameterized", m.group(1)


def scan_cells_parameterized(fa, roots: Sequence[Path], expected_sets: Sequence[str], claims_by_set: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any]:
    harness_errors: list[str] = []
    warnings: list[str] = []
    root_infos = []
    located: dict[tuple[str, int], tuple[Path, str, Path]] = {}
    expected_set_set = set(expected_sets)
    for root in roots:
        root = Path(root).expanduser().resolve()
        try:
            shape, host = parameterized_root_shape_and_host(root)
        except ValueError:
            harness_errors.append("root_name_shape_error")
            continue
        if not root.is_dir():
            harness_errors.append("missing_root")
            continue
        log_path = root / "runner.log"
        uncaught = 0
        if log_path.is_file():
            uncaught = len(fa.UNCaught_ERROR_RE.findall(log_path.read_text(encoding="utf-8", errors="replace")))
        if uncaught:
            harness_errors.append("uncaught_harness_exception_in_runner_log")
        root_infos.append({"root_name": root.name, "host": host, "shape": shape, "uncaught_error_markers": uncaught})
        cells_dir = root / "cells"
        if not cells_dir.is_dir():
            harness_errors.append("missing_cells_directory")
            continue
        for rep_dir in sorted(cells_dir.glob("set_*/r*")):
            m = re.fullmatch(r"r(\d+)", rep_dir.name)
            if not m:
                continue
            set_id = rep_dir.parent.name
            rep = int(m.group(1))
            if set_id not in expected_set_set or rep not in fa.REPS:
                harness_errors.append("unexpected_cell_in_wave_root")
                continue
            key = (set_id, rep)
            if key in located:
                harness_errors.append("duplicate_cell_across_roots")
                continue
            located[key] = (root, host, rep_dir)

    cells: dict[tuple[str, int], dict[str, Any]] = {}
    for set_id in expected_sets:
        for rep in fa.REPS:
            key = (set_id, rep)
            if key not in located:
                harness_errors.append("missing_assigned_cell")
                continue
            root, host, rep_dir = located[key]
            cell = fa.load_rep_cell(root, host, set_id, rep, rep_dir, claims_by_set[set_id])
            harness_errors.extend(cell["harness_errors"])
            cells[key] = cell
    return {
        "cells": cells,
        "harness_errors": sorted(harness_errors),
        "error_counts": dict(sorted({x: harness_errors.count(x) for x in set(harness_errors)}.items())),
        "root_infos": root_infos,
        "input_shape": "parameterized",
        "warnings": warnings,
    }


def scan_inputs(fa, roots: Sequence[Path], set_order: Sequence[str], claims_by_set: Mapping[str, list[dict[str, Any]]]) -> tuple[dict[str, Any], str]:
    formal_shape = all(
        fa.FORMAL_ROOT_RE.fullmatch(Path(root).name) or fa.PILOT2C_ROOT_RE.fullmatch(Path(root).name)
        for root in roots
    )
    if formal_shape:
        return fa.scan_cells(roots, set_order, claims_by_set), "formal_analysis.scan_cells"
    return scan_cells_parameterized(fa, roots, set_order, claims_by_set), "parameterized_same_cell_layout"


def require_no_harness_errors(scanned: Mapping[str, Any]) -> None:
    errors = list(scanned.get("harness_errors") or [])
    if errors:
        counts: dict[str, int] = {}
        for err in errors:
            counts[err] = counts.get(err, 0) + 1
        raise ReviewLoadError("input artifacts fail closed: " + json.dumps(dict(sorted(counts.items())), sort_keys=True))


def validate_flag_ids(cells: Mapping[tuple[str, int], Mapping[str, Any]], claims_by_set: Mapping[str, list[dict[str, Any]]]) -> None:
    bad = []
    for (set_id, rep), cell in sorted(cells.items()):
        valid = {str(c["id"]) for c in claims_by_set[set_id]}
        initial = {str(x) for x in (cell["arms"]["L"]["cell_doc"].get("c0_flagged_ids") or [])}
        unknown = sorted(initial - valid)
        if unknown:
            bad.append(f"{set_id}/r{rep}:c0:{len(unknown)}")
    if bad:
        raise ReviewLoadError("flag ids outside manifest claims: " + ",".join(bad))


def full_correct_map(cells: Mapping[tuple[str, int], Mapping[str, Any]], keys: set[tuple[str, int]], scorer_version: str, arm: str) -> dict[tuple[str, int], bool]:
    return {key: bool(cells[key]["scores"][scorer_version][arm]["full_correct"]) for key in sorted(keys)}


def frozen_detector_comparison(frozen: Mapping[str, Any], aggregate: Mapping[str, Any]) -> dict[str, Any]:
    try:
        frozen_overall = frozen["scorer_analyses"][PRIMARY_SCORER]["detector_gate_first"]["overall"]
    except Exception as exc:
        raise ReviewLoadError("frozen analysis lacks primary detector overall table") from exc
    checks = {
        "rows_total": (int(frozen_overall.get("rows_total", -1)), int(aggregate["overall"]["rows_total"])),
        "filled_rows": (int(frozen_overall.get("filled_rows", -1)), int(aggregate["overall"]["filled_rows"])),
        "blank_rows_excluded": (int(frozen_overall.get("blank_rows_excluded", -1)), int(aggregate["overall"]["blank_rows_excluded"])),
        "parse_error_rows_excluded": (int(frozen_overall.get("parse_error_rows_excluded", -1)), int(aggregate["overall"]["parse_error_rows_excluded"])),
        "correct_rows": (int(frozen_overall.get("correct_rows", -1)), int(aggregate["overall"]["correct_rows"])),
        "wrong_rows": (int(frozen_overall.get("wrong_rows", -1)), int(aggregate["overall"]["wrong_rows"])),
        "wrong_rows_flagged_num": (int((frozen_overall.get("wrong_rows_flagged") or {}).get("num", -1)), int(aggregate["overall"]["wrong_rows_flagged"]["num"])),
        "wrong_rows_flagged_den": (int((frozen_overall.get("wrong_rows_flagged") or {}).get("den", -1)), int(aggregate["overall"]["wrong_rows_flagged"]["den"])),
        "correct_rows_flagged_num": (int((frozen_overall.get("correct_rows_flagged") or {}).get("num", -1)), int(aggregate["overall"]["correct_rows_flagged"]["num"])),
        "correct_rows_flagged_den": (int((frozen_overall.get("correct_rows_flagged") or {}).get("den", -1)), int(aggregate["overall"]["correct_rows_flagged"]["den"])),
    }
    mismatches = [name for name, (left, right) in checks.items() if left != right]
    return {
        "compared_fields": sorted(checks),
        "matches": not mismatches,
        "mismatch_fields": mismatches,
    }


def compare_expected(line_summary: Mapping[str, Any]) -> dict[str, Any]:
    out = {}
    for name, expected in EXPECTED_C0.items():
        actual = line_summary[name]
        match = int(actual["num"]) == int(expected["num"]) and int(actual["den"]) == int(expected["den"])
        out[name] = {
            "expected": {"num": expected["num"], "den": expected["den"], "rate": expected["num"] / expected["den"]},
            "actual": actual,
            "matches": match,
            "actual_minus_expected_num": int(actual["num"]) - int(expected["num"]),
            "actual_minus_expected_den": int(actual["den"]) - int(expected["den"]),
        }
    out["all_match"] = all(v["matches"] for k, v in out.items() if isinstance(v, dict))
    return out


def build_l_final_rows(
    cells: Mapping[tuple[str, int], Mapping[str, Any]],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
    scorer_version: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], set[tuple[str, int]]]:
    rows: list[dict[str, Any]] = []
    included_keys: set[tuple[str, int]] = set()
    total = len(cells)
    infra_excluded = 0
    missing_or_invalid_field = 0
    with_rounds = rounds_agree = rounds_mismatch = 0
    unknown_bad = []
    for (set_id, rep), cell in sorted(cells.items()):
        if bool(cell["c0"]["infra_void"]) or bool(cell["arms"]["L"]["infra_void"]):
            infra_excluded += 1
            continue
        ldoc = cell["arms"]["L"]["cell_doc"]
        final_ids_obj = ldoc.get("final_flagged_ids")
        if not isinstance(final_ids_obj, list):
            missing_or_invalid_field += 1
            continue
        final_ids = {str(x) for x in final_ids_obj}
        valid = {str(c["id"]) for c in claims_by_set[set_id]}
        unknown = sorted(final_ids - valid)
        if unknown:
            unknown_bad.append(f"{set_id}/r{rep}:{len(unknown)}")
            continue
        round_metas = list(ldoc.get("rounds") or [])
        if round_metas:
            with_rounds += 1
            last_post = {str(x) for x in (round_metas[-1].get("post_flagged_ids") or [])}
            if last_post == final_ids:
                rounds_agree += 1
            else:
                rounds_mismatch += 1
        score = cell["scores"][scorer_version]["L"]
        included_keys.add((set_id, rep))
        for claim in claims_by_set[set_id]:
            cid = str(claim["id"])
            srow = score["rows"][cid]
            rows.append({
                "set": set_id,
                "rep": rep,
                "host": cell["host"],
                "claim_id": cid,
                "filled": bool(srow["filled"]),
                "verdict": srow["verdict"] if srow["filled"] else None,
                "m1_flag": cid in final_ids,
            })
    if unknown_bad:
        raise ReviewLoadError("final flag ids outside manifest claims: " + ",".join(unknown_bad))
    coverage = {
        "field_name": "L/cell.json:final_flagged_ids",
        "cells_total": total,
        "infra_void_cells_excluded": infra_excluded,
        "cells_after_infra_exclusion": total - infra_excluded,
        "cells_with_valid_field": len(included_keys),
        "cells_missing_or_invalid_field": missing_or_invalid_field,
        "coverage_ratio": frac(len(included_keys), total - infra_excluded),
        "rounds_metadata": {
            "cells_with_rounds": with_rounds,
            "final_equals_last_post_flagged_ids": rounds_agree,
            "final_differs_from_last_post_flagged_ids": rounds_mismatch,
        },
    }
    return rows, coverage, included_keys


def public_row_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    out = {
        "set": row["set"],
        "rep": row["rep"],
        "claim_id": row["claim_id"],
        "filled": bool(row["filled"]),
        "verdict": row.get("verdict"),
        "flagged": flagged(row),
    }
    for key in ("D1", "D2", "D3"):
        if key in row:
            out[key] = bool(row[key])
    return out


def analyze_review_load(roots: Sequence[Path], manifest_path: Path, frozen_analysis_path: Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    fa, program_hashes, repo = load_formal_analysis()
    set_order, claims_by_set, _manifest = fa.load_manifest(manifest_path)
    scanned, scan_mode = scan_inputs(fa, roots, set_order, claims_by_set)
    require_no_harness_errors(scanned)
    cells = scanned["cells"]
    fa.score_cells(cells, claims_by_set, PRIMARY_SCORER)
    validate_flag_ids(cells, claims_by_set)

    det_rows, det_integrity = fa.detector_rows(cells, claims_by_set, PRIMARY_SCORER)
    if det_integrity.get("detector_integrity_mismatch_cells") or det_integrity.get("missing_flag_artifact_cells"):
        raise ReviewLoadError("c0 detector integrity fail closed: " + json.dumps(det_integrity, sort_keys=True))
    det_aggregate = fa.detector_aggregate(det_rows)
    frozen = load_json(frozen_analysis_path)
    frozen_check = frozen_detector_comparison(frozen, det_aggregate)
    if not frozen_check["matches"]:
        raise ReviewLoadError("frozen detector aggregate mismatch: " + ",".join(frozen_check["mismatch_fields"]))

    c0_line = summarize_line_level(det_rows)
    c0_keys = {(str(row["set"]), int(row["rep"])) for row in det_rows}
    c0_doc, c0_doc_details = summarize_documents(det_rows, full_correct_map(cells, c0_keys, PRIMARY_SCORER, "c0"))

    l_rows, l_coverage, l_keys = build_l_final_rows(cells, claims_by_set, PRIMARY_SCORER)
    if l_coverage["cells_with_valid_field"] == 0:
        l_result = {
            "status": "無此欄位，無法計算",
            "field_coverage": l_coverage,
            "line_level": None,
            "document_level": None,
        }
        l_doc_details: list[dict[str, Any]] = []
    else:
        l_line = summarize_line_level(l_rows)
        l_doc, l_doc_details = summarize_documents(l_rows, full_correct_map(cells, l_keys, PRIMARY_SCORER, "L"))
        l_result = {
            "status": "computed" if l_coverage["cells_missing_or_invalid_field"] == 0 else "computed_partial_coverage",
            "field_coverage": l_coverage,
            "line_level": l_line,
            "document_level": l_doc,
        }

    result = {
        "schema": SCHEMA,
        "rules_version": RULES_VERSION,
        "scope_statement": SCOPE_STATEMENT,
        "generated_utc": utc_now(),
        "program": {
            "review_load_py_sha256": sha256_file(Path(__file__).resolve()),
            **program_hashes,
        },
        "inputs": {
            "root_names": [x["root_name"] for x in scanned["root_infos"]],
            "root_count": len(scanned["root_infos"]),
            "manifest_sha256": sha256_file(manifest_path),
            "frozen_analysis_sha256": sha256_file(frozen_analysis_path),
            "scorer_version": PRIMARY_SCORER,
            "scan_mode": scan_mode,
            "input_shape": scanned.get("input_shape"),
        },
        "validity": {
            "assigned_cells": len(cells),
            "harness_error_counts": scanned.get("error_counts") or {},
            "detector_integrity": det_integrity,
            "frozen_detector_consistency": frozen_check,
        },
        "commissioner_expected_c0_comparison": compare_expected(c0_line),
        "c0": {
            "signal": "L/cell.json:c0_flagged_ids",
            "line_level": c0_line,
            "document_level": c0_doc,
        },
        "l_final": l_result,
    }
    private = {
        "row_detail_c0.jsonl": [public_row_detail(r) for r in det_rows],
        "document_detail_c0.jsonl": c0_doc_details,
        "row_detail_l_final.jsonl": [public_row_detail(r) for r in l_rows],
        "document_detail_l_final.jsonl": l_doc_details,
    }
    return result, private


def write_private_jsonl(private_dir: Path, private: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any]:
    private_dir.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, rows in sorted(private.items()):
        text = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
        data = text.encode("utf-8")
        (private_dir / name).write_bytes(data)
        out[name] = {"sha256": sha256_bytes(data), "rows": len(rows)}
    return out


def fmt_frac(obj: Mapping[str, Any]) -> str:
    rate = obj.get("rate")
    rendered = "null" if rate is None else f"{rate:.6f}"
    return f"{obj['num']}/{obj['den']} = {rendered}"


def add_line_section(lines: list[str], prefix: str, line: Mapping[str, Any]) -> None:
    lines.extend([
        f"- 總行數：{line['rows_total']}；有填：{line['filled_rows']}；空白／缺失：{line['blank_rows']}；parse_error（排除）：{line['parse_error_rows_excluded']}",
        f"- 已填可判行：{line['adjudicable_rows']}；對行：{line['correct_rows']}；錯行：{line['wrong_rows']}",
        f"- 要看的比例：{fmt_frac(line['review_ratio'])}",
        f"- 涵蓋的錯行比例：{fmt_frac(line['covered_wrong_ratio'])}",
        f"- 沒被標、直接收下的行裡錯的比例：{fmt_frac(line['unflagged_wrong_ratio'])}",
        f"- 被標行總數（含空白與 parse error）：{line['flagged_rows_total_including_blank_and_parse_error']}",
        "",
        f"### {prefix}空白拆分",
        "",
        f"- 空白行總數：{line['blank_split']['blank_rows_total']}；被標空白：{line['blank_split']['blank_rows_flagged']}；未被標空白：{line['blank_split']['blank_rows_unflagged']}",
    ])
    for key, label in (("blank_caused", "空白造成"), ("filled_suspicious_caused", "有填但可疑造成")):
        part = line["blank_split"][key]
        lines.append(
            f"- {label}：要看 {part['review_rows']} 行；涵蓋錯行 {part['covered_wrong_rows']} 行"
            f"（占全部錯行 {fmt_frac(part['covered_wrong_share_of_all_wrong'])}）；"
            f"其中 correct {part['correct_rows']}、wrong/wrong_incomplete {part['wrong_rows']}、parse_error {part['parse_error_rows']}"
        )
    lines.append("")


def add_doc_section(lines: list[str], prefix: str, doc: Mapping[str, Any]) -> None:
    four = doc["four_cells"]
    lines.extend([
        "| 是否有行被標 | 整份全對 | 有錯 | 合計 |",
        "|---|---:|---:|---:|",
        f"| 沒有 | {four['no_flag']['full_correct']} | {four['no_flag']['with_error']} | {four['no_flag']['total']} |",
        f"| 有 | {four['flagged']['full_correct']} | {four['flagged']['with_error']} | {four['flagged']['total']} |",
        "",
        f"- 份數總計：{doc['documents_total']}",
        f"- 人若只打開有被標的報告，要看：{fmt_frac(doc['reviewed_documents_ratio'])}",
        f"- 會放過其實有錯的份數：{doc['missed_error_documents']}",
        f"- 占全部有錯份數比例：{fmt_frac(doc['missed_error_share_of_error_documents'])}（全部有錯 {doc['error_documents_total']} 份）",
        "- 有被標份數的空白拆分："
        f"blank_only {doc['flagged_blank_classification']['blank_only']}、"
        f"filled_suspicious_only {doc['flagged_blank_classification']['filled_suspicious_only']}、"
        f"both {doc['flagged_blank_classification']['both']}、"
        f"any_filled_suspicious {doc['flagged_blank_classification']['any_filled_suspicious']}",
        "",
    ])


def render_markdown(result: Mapping[str, Any]) -> str:
    lines = [
        "# 正式批事後描述性分析：人只需要看哪些",
        "",
        f"**{SCOPE_STATEMENT}**",
        "",
        "本檔只含計數與比例；不含答案值、實體名、頁名、題目文字或私有路徑。",
        "",
        "## 1. c0 初稿：行層級",
        "",
    ]
    add_line_section(lines, "c0 ", result["c0"]["line_level"])
    lines.extend(["## 2. c0 初稿：整份層級", ""])
    add_doc_section(lines, "c0 ", result["c0"]["document_level"])

    lines.extend(["## 3. L 臂修完之後", ""])
    l_final = result["l_final"]
    cov = l_final["field_coverage"]
    lines.extend([
        f"- 欄位狀態：{l_final['status']}",
        f"- 使用欄位：`{cov['field_name']}`",
        f"- 欄位覆蓋：{cov['cells_with_valid_field']}/{cov['cells_after_infra_exclusion']} 份（infra-void 排除 {cov['infra_void_cells_excluded']} 份；缺或无效欄位 {cov['cells_missing_or_invalid_field']} 份）",
        f"- 最後一輪交查：有輪次 metadata {cov['rounds_metadata']['cells_with_rounds']} 份；final 等於最後 post {cov['rounds_metadata']['final_equals_last_post_flagged_ids']} 份；不一致 {cov['rounds_metadata']['final_differs_from_last_post_flagged_ids']} 份",
        "",
    ])
    if l_final["line_level"] is None:
        lines.append("無此欄位，無法計算。")
        lines.append("")
    else:
        lines.extend(["### 3a. L 最終報告：行層級", ""])
        add_line_section(lines, "L ", l_final["line_level"])
        lines.extend(["### 3b. L 最終報告：整份層級", ""])
        add_doc_section(lines, "L ", l_final["document_level"])

    lines.extend(["## 4. 交辦方預期值比對（只限 c0）", ""])
    cmp_obj = result["commissioner_expected_c0_comparison"]
    labels = {
        "review_ratio": "要看的比例",
        "covered_wrong_ratio": "涵蓋的錯行比例",
        "unflagged_wrong_ratio": "沒被標、直接收下的行裡錯的比例",
    }
    for key, label in labels.items():
        row = cmp_obj[key]
        status = "一致" if row["matches"] else "不一致"
        lines.append(
            f"- {label}：預期 {row['expected']['num']}/{row['expected']['den']}；"
            f"實算 {fmt_frac(row['actual'])}；{status}"
            f"（分子差 {row['actual_minus_expected_num']}，分母差 {row['actual_minus_expected_den']}）"
        )
    lines.extend([
        "",
        "## 5. 私有明細雜湊",
        "",
    ])
    for name, obj in sorted((result.get("private_outputs") or {}).items()):
        lines.append(f"- `{name}`: rows={obj['rows']}, sha256=`{obj['sha256']}`")
    lines.extend(["", "規則版本：v1。規則未在查看結果後修改。", ""])
    return "\n".join(lines)


def write_outputs(result: dict[str, Any], private: Mapping[str, list[dict[str, Any]]], out_dir: Path, private_dir: Path, stem: str) -> dict[str, Any]:
    private_hashes = write_private_jsonl(private_dir, private)
    result["private_outputs"] = private_hashes
    out_dir.mkdir(parents=True, exist_ok=True)
    json_name = f"{stem}.json"
    md_name = f"{stem.upper()}.md"
    json_text = canonical_json(result)
    md_text = render_markdown(result)
    (out_dir / json_name).write_text(json_text, encoding="utf-8")
    (out_dir / md_name).write_text(md_text, encoding="utf-8")
    return {
        "json_name": json_name,
        "json_sha256": sha256_bytes(json_text.encode("utf-8")),
        "markdown_name": md_name,
        "markdown_sha256": sha256_bytes(md_text.encode("utf-8")),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--roots", type=Path, nargs="+", required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--frozen-analysis", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--private-out-dir", type=Path, required=True)
    ap.add_argument("--output-stem", default="review_load_formal")
    args = ap.parse_args(argv)

    try:
        result, private = analyze_review_load(args.roots, args.manifest, args.frozen_analysis)
        written = write_outputs(result, private, args.out_dir, args.private_out_dir, args.output_stem)
    except ReviewLoadError as exc:
        print(f"review_load fail-closed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "status": "ok",
        "scope_statement": SCOPE_STATEMENT,
        **written,
        "c0_review_ratio": result["c0"]["line_level"]["review_ratio"],
        "c0_expected_all_match": result["commissioner_expected_c0_comparison"]["all_match"],
        "l_status": result["l_final"]["status"],
    }, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
