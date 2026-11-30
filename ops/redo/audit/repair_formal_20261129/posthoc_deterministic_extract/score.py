#!/usr/bin/env python3
"""Score the frozen post-hoc deterministic extraction reference, rules v1.

This is a post-hoc descriptive analysis, not a preregistered comparison.  It
performs no statistical test and emits no superiority or inferiority judgment.
Private input locations are supplied through ``D2_PRIVATE``; no private path is
hard-coded here.  Repo outputs are aggregate counts, rates, and hashes only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[5]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.analysis import formal_analysis as FA  # noqa: E402
from ops.redo.audit.repair_formal_20261129.posthoc_deterministic_extract import extract as EX  # noqa: E402

SCHEMA = "vacant.repair.posthoc_det_extract_score/1"
SUMMARY_SCHEMA = "vacant.repair.posthoc_det_extract_score_summary/1"
ROW_SCHEMA = "vacant.repair.posthoc_det_extract_score_row/1"
RULES_VERSION = "v1"
SCORER_VERSION = FA.PRIMARY_SCORER
EXPECTED_CELLS = EX.EXPECTED_CELLS
EXPECTED_FORMAL_FULL_CORRECT = {"L": 119, "F": 145, "A": 87}
ANALYSIS_STATUS_ZH = "事後描述性分析，非預註冊比較；不做檢定；不寫勝過／不如的判定句"
TASK_FAMILY_SCOPE_ZH = (
    "規則 v1 是在看過頁面結構（不看答案）後為這個任務族的表格版式寫的。"
    "所以這是「針對單一任務族、事先寫好專用解析器」的上限參考，不代表通用擷取。"
)
EB_METHOD_ZH = (
    "E-b 以 c0/report.md 為底，只把 L/cell.json:c0_flagged_ids 中的必要行換成 E-a 擷取值；"
    "擷取不到時保留 c0 原值或原缺失狀態，其他行不動。被標行若在初稿中缺失且擷取得到，"
    "以 canonical template 行補回；這是對缺失必要行的機械還原，不更動任何未標行。"
)
REQUESTED_TRANSITION_PAIRS = {
    "W_to_C": ("W", "C"),
    "B_to_C": ("B", "C"),
    "C_to_W": ("C", "W"),
    "B_to_W": ("B", "W"),
}
FORMAL_ARMS_REPORTED = ("c0", "A", "L", "F")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rate(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def write_text_bytes(path: Path, payload: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return sha256_bytes(payload)


def write_json_ordered(path: Path, payload: Mapping[str, Any]) -> str:
    data = (json.dumps(payload, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    return write_text_bytes(path, data)


def formal_roots(private_root: Path) -> list[Path]:
    """The sixteen formal wave roots, named explicitly so replication batches are never scanned."""
    return [
        private_root / f"repairformal_w{wave:02d}_q9_{host}"
        for wave in range(1, 9)
        for host in (1003, 1004)
    ]


def load_formal_cells(private_root: Path, manifest_path: Path) -> tuple[list[str], dict[str, list[dict[str, Any]]], dict[tuple[str, int], dict[str, Any]]]:
    set_order, claims_by_set, _manifest = FA.load_manifest(manifest_path)
    scanned = FA.scan_cells(formal_roots(private_root), set_order, claims_by_set)
    if scanned["harness_errors"]:
        raise ValueError(f"formal input scan failed closed: {dict(scanned['error_counts'])}")
    cells = scanned["cells"]
    if len(cells) != EXPECTED_CELLS:
        raise ValueError(f"formal cell count mismatch: expected {EXPECTED_CELLS}, got {len(cells)}")
    expected_keys = {(set_id, rep) for set_id in set_order for rep in FA.REPS}
    if set(cells) != expected_keys:
        raise ValueError("formal cell keys do not match manifest sets times two reps")
    FA.score_cells(cells, claims_by_set, SCORER_VERSION)
    return set_order, claims_by_set, cells


def load_extraction_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_number, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("schema") != EX.SCHEMA:
                raise ValueError(f"extraction row {line_number} has unexpected schema")
            if row.get("rules_version") != RULES_VERSION:
                raise ValueError(f"extraction row {line_number} has unexpected rules version")
            if row.get("pool") not in EX.POOL_ORDER:
                raise ValueError(f"extraction row {line_number} has unknown pool")
            rows.append(row)
    if not rows:
        raise ValueError("extraction input has no rows")
    return rows


def validate_extraction_frame(
    rows: Sequence[Mapping[str, Any]],
    cells: Mapping[tuple[str, int], Mapping[str, Any]],
    claims_by_set: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[tuple[str, str, int], dict[str, Mapping[str, Any]]]:
    expected: set[tuple[str, str, int, str]] = set()
    for set_id, rep in cells:
        for pool in EX.POOL_ORDER:
            for claim in claims_by_set[set_id]:
                expected.add((pool, set_id, rep, str(claim["id"])))

    seen: set[tuple[str, str, int, str]] = set()
    duplicates = 0
    for row in rows:
        key = (str(row["pool"]), str(row["set"]), int(row["rep"]), str(row["claim_id"]))
        if key in seen:
            duplicates += 1
        seen.add(key)
    missing = expected - seen
    extra = seen - expected
    if duplicates or missing or extra:
        raise ValueError(
            "extraction row frame mismatch: "
            f"duplicates={duplicates}, missing={len(missing)}, extra={len(extra)}"
        )

    out: dict[tuple[str, str, int], dict[str, Mapping[str, Any]]] = {}
    for row in rows:
        out.setdefault((str(row["pool"]), str(row["set"]), int(row["rep"])), {})[str(row["claim_id"])] = row
    return out


def canonical_report_from_extraction(
    claims: Sequence[Mapping[str, Any]],
    extraction_rows: Mapping[str, Mapping[str, Any]],
) -> str:
    lines = []
    for claim in claims:
        cid = str(claim["id"])
        row = extraction_rows[cid]
        value = str(row.get("value") or "") if row.get("filled") else ""
        lines.append(f"{claim['template_line']}{value}")
    return "\n".join(lines) + "\n"


def _split_newline(raw_line: str) -> tuple[str, str]:
    if raw_line.endswith("\r\n"):
        return raw_line[:-2], "\r\n"
    if raw_line.endswith("\n") or raw_line.endswith("\r"):
        return raw_line[:-1], raw_line[-1]
    return raw_line, ""


def replacement_line_specs(
    claims: Sequence[Mapping[str, Any]],
    target_claim_ids: set[str],
) -> dict[str, tuple[str, str]]:
    specs: dict[str, tuple[str, str]] = {}
    for claim in claims:
        cid = str(claim["id"])
        if cid not in target_claim_ids:
            continue
        template = str(claim["template_line"])
        prefix = template if template.endswith(" ") else (template.rstrip() + " ")
        key = template.rstrip().rstrip(":").rstrip()
        specs[cid] = (key, prefix)
    return specs


def replace_flagged_lines_with_extracted(
    report_text: str,
    claims: Sequence[Mapping[str, Any]],
    target_claim_ids: Sequence[str],
    extracted_values: Mapping[str, str],
) -> tuple[str, dict[str, dict[str, bool]]]:
    """Replace only targeted claim values, preserving every untargeted line.

    ``extracted_values`` must already omit unavailable extractions.  The first
    physical line matching a target's frozen template prefix is replaced.  If a
    targeted required line is absent and an extracted value exists, that one
    canonical template line is appended; otherwise the c0 missing state is kept.
    The return value is the new report plus per-target mechanical actions.
    """
    target_set = {str(x) for x in target_claim_ids}
    if len(target_set) != len(list(target_claim_ids)):
        raise ValueError("target claim ids contain duplicates")
    specs = replacement_line_specs(claims, target_set)
    missing_spec_targets = sorted(target_set - set(specs))
    if missing_spec_targets:
        raise ValueError(f"target claim ids absent from claims: {len(missing_spec_targets)}")

    actions = {
        cid: {
            "target_present": False,
            "extraction_available": cid in extracted_values and bool(str(extracted_values[cid]).strip()),
            "replaced": False,
            "restored_missing": False,
        }
        for cid in sorted(target_set)
    }
    if not target_set:
        return report_text, actions

    parsed = FA.FB.parse_report_lines(report_text, claims)
    target_line_numbers = {
        cid: (parsed[cid]["line"] if cid in parsed else None)
        for cid in specs
    }
    present_target_lines = [int(line) for line in target_line_numbers.values() if line is not None]
    if len(set(present_target_lines)) != len(present_target_lines):
        raise ValueError("target claims resolve to the same physical report line")
    line_number_to_cid = {
        int(line): cid
        for cid, line in target_line_numbers.items()
        if line is not None
    }

    raw_lines = report_text.splitlines(keepends=True)
    out_lines: list[str] = []
    for line_number, raw in enumerate(raw_lines, start=1):
        hit_cid = line_number_to_cid.get(line_number)
        if hit_cid is None:
            out_lines.append(raw)
            continue
        _logical, newline = _split_newline(raw)
        actions[hit_cid]["target_present"] = True
        if actions[hit_cid]["extraction_available"]:
            _key, prefix = specs[hit_cid]
            out_lines.append(f"{prefix}{extracted_values[hit_cid]}{newline}")
            actions[hit_cid]["replaced"] = True
        else:
            out_lines.append(raw)

    missing_to_restore = [
        cid for cid in sorted(specs)
        if target_line_numbers.get(cid) is None and actions[cid]["extraction_available"]
    ]
    if missing_to_restore:
        newline = "\r\n" if report_text.endswith("\r\n") else "\n"
        if out_lines and not report_text.endswith(("\n", "\r")):
            logical, old_newline = _split_newline(out_lines[-1])
            out_lines[-1] = logical + old_newline + newline
        for cid in missing_to_restore:
            _key, prefix = specs[cid]
            out_lines.append(f"{prefix}{extracted_values[cid]}{newline}")
            actions[cid]["replaced"] = True
            actions[cid]["restored_missing"] = True

    return "".join(out_lines), actions


def empty_ea_aggregate() -> dict[str, Any]:
    return {
        "required_lines": 0,
        "filled_lines": 0,
        "correct_filled_lines": 0,
        "full_correct_cells": 0,
        "unfilled_reason_counts": {reason: 0 for reason in EX.REASONS},
    }


def finish_ea_aggregate(agg: Mapping[str, Any]) -> dict[str, Any]:
    filled = int(agg["filled_lines"])
    required = int(agg["required_lines"])
    correct = int(agg["correct_filled_lines"])
    full = int(agg["full_correct_cells"])
    return {
        "required_lines": required,
        "filled_lines": filled,
        "filled_ratio": rate(filled, required),
        "correct_filled_lines": correct,
        "correct_among_filled_ratio": rate(correct, filled),
        "full_correct_cells": full,
        "full_correct_denominator_cells": EXPECTED_CELLS,
        "full_correct_ratio": rate(full, EXPECTED_CELLS),
        "unfilled_reason_counts": dict(agg["unfilled_reason_counts"]),
    }


def transition_bundle(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
    replacement_l_scores: Mapping[tuple[str, int], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    use_cells: Mapping[tuple[str, int], dict[str, Any]]
    if replacement_l_scores is None:
        use_cells = cells
    else:
        copied: dict[tuple[str, int], dict[str, Any]] = {}
        for key, cell in cells.items():
            version_scores = dict(cell["scores"][SCORER_VERSION])
            version_scores["L"] = replacement_l_scores[key]
            scores = dict(cell.get("scores") or {})
            scores[SCORER_VERSION] = version_scores
            copied[key] = {**cell, "scores": scores}
        use_cells = copied

    result = FA.transition_analysis(use_cells, claims_by_set, SCORER_VERSION)
    rows = list(result["_rows_by_arm"]["L"])
    exact = Counter((str(r["initial_broad"]), str(r["final_broad"])) for r in rows)
    requested = {
        name: int(exact.get(pair, 0))
        for name, pair in REQUESTED_TRANSITION_PAIRS.items()
    }
    return {
        "rows": rows,
        "row_count": len(rows),
        "requested_transition_counts": requested,
        "formal_transition_counts": dict(result["L"]["transition_counts"]),
    }


def transition_row_map(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, int, str], Mapping[str, Any]]:
    return {(str(r["set"]), int(r["rep"]), str(r["claim_id"])): r for r in rows}


def index_links(index_html: str) -> list[tuple[str, str]]:
    root = EX.parse_html(index_html)
    out = []
    for node in root.iter("a"):
        out.append((str(node.attrs.get("href") or ""), EX.node_text(node)))
    return out


def flat_href_name(href: str) -> str:
    path = urllib.parse.unquote(str(href or "").split("#", 1)[0].split("?", 1)[0]).lstrip("/")
    if not path or "/" in path or path in {".", ".."}:
        return ""
    return path


def entity_page_check(
    set_order: Sequence[str],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
    cells: Mapping[tuple[str, int], dict[str, Any]],
) -> dict[str, Any]:
    pair_specs: dict[tuple[str, str], str] = {}
    inconsistent_pin_pairs = 0
    for set_id in set_order:
        seen_in_set: dict[str, str] = {}
        for claim in claims_by_set[set_id]:
            entity = str(claim.get("entity") or "")
            pinned = str((claim.get("source_pages") or [""])[0])
            if entity in seen_in_set and seen_in_set[entity] != pinned:
                inconsistent_pin_pairs += 1
            seen_in_set[entity] = pinned
        for entity, pinned in seen_in_set.items():
            pair_specs[(set_id, entity)] = pinned

    rep_index_mismatches = 0
    exact_same = exact_different = no_exact = ambiguous_exact = missing_index = 0
    href_not_in_site = 0
    for set_id in set_order:
        c0_r1 = cells[(set_id, 1)]["path"] / "c0" / "site_frozen"
        c0_r2 = cells[(set_id, 2)]["path"] / "c0" / "site_frozen"
        idx1 = c0_r1 / "index.html"
        idx2 = c0_r2 / "index.html"
        if not idx1.is_file() or not idx2.is_file() or sha256_bytes(idx1.read_bytes()) != sha256_bytes(idx2.read_bytes()):
            rep_index_mismatches += 1
        if not idx1.is_file():
            missing_index += sum(1 for sid, _entity in pair_specs if sid == set_id)
            continue
        links = index_links(idx1.read_text(encoding="utf-8", errors="replace"))
        frozen_names = {p.name for p in c0_r1.glob("*.html")}
        for (sid, entity), pinned in sorted(pair_specs.items()):
            if sid != set_id:
                continue
            matched = {flat_href_name(href) for href, text in links if text == entity}
            matched.discard("")
            if not matched:
                no_exact += 1
            elif len(matched) > 1:
                ambiguous_exact += 1
            else:
                mapped = next(iter(matched))
                if mapped not in frozen_names:
                    href_not_in_site += 1
                if mapped == pinned:
                    exact_same += 1
                else:
                    exact_different += 1
    total = len(pair_specs)
    return {
        "entity_page_pairs": total,
        "exact_link_match_entities": exact_same + exact_different,
        "same_as_pinned_entities": exact_same,
        "same_as_pinned_ratio": rate(exact_same, total),
        "different_from_pinned_entities": exact_different,
        "no_exact_link_entities": no_exact,
        "ambiguous_exact_link_entities": ambiguous_exact,
        "href_target_not_in_frozen_site_entities": href_not_in_site,
        "missing_index_entities": missing_index,
        "inconsistent_entity_pin_pairs": inconsistent_pin_pairs,
        "r1_r2_index_sha_mismatch_sets": rep_index_mismatches,
    }


def compute(private_root: Path, manifest_path: Path, extraction_path: Path) -> dict[str, Any]:
    set_order, claims_by_set, cells = load_formal_cells(private_root, manifest_path)
    extraction_rows = load_extraction_rows(extraction_path)
    extraction_index = validate_extraction_frame(extraction_rows, cells, claims_by_set)

    ea_raw = {pool: empty_ea_aggregate() for pool in EX.POOL_ORDER}
    extraction_scores: dict[str, dict[tuple[str, int], dict[str, Any]]] = {pool: {} for pool in EX.POOL_ORDER}
    eb_scores: dict[str, dict[tuple[str, int], dict[str, Any]]] = {pool: {} for pool in EX.POOL_ORDER}
    eb_actions: dict[str, dict[tuple[str, int], dict[str, dict[str, bool]]]] = {pool: {} for pool in EX.POOL_ORDER}
    replacement_counts = {
        pool: {
            "flagged_rows_total": 0,
            "extraction_unavailable_rows": 0,
            "replaced_rows": 0,
            "restored_missing_rows": 0,
            "target_missing_rows": 0,
        }
        for pool in EX.POOL_ORDER
    }

    for pool in EX.POOL_ORDER:
        for set_id, rep in sorted(cells):
            cell_key = (set_id, rep)
            claims = claims_by_set[set_id]
            row_map = extraction_index[(pool, set_id, rep)]

            pure_text = canonical_report_from_extraction(claims, row_map)
            pure_score = FA.score_report_text(pure_text, claims, SCORER_VERSION)
            extraction_scores[pool][cell_key] = pure_score
            agg = ea_raw[pool]
            agg["required_lines"] += int(pure_score["lines_total"])
            agg["full_correct_cells"] += int(bool(pure_score["full_correct"]))
            for claim in claims:
                cid = str(claim["id"])
                extraction_row = row_map[cid]
                if extraction_row.get("filled"):
                    agg["filled_lines"] += 1
                    if pure_score["rows"][cid]["detailed_state"] == "correct":
                        agg["correct_filled_lines"] += 1
                else:
                    reason = str(extraction_row.get("unfilled_reason") or EX.REASON_OTHER)
                    if reason not in EX.REASONS:
                        reason = EX.REASON_OTHER
                    agg["unfilled_reason_counts"][reason] += 1

            flagged_ids = [str(x) for x in (cells[cell_key]["arms"]["L"]["cell_doc"].get("c0_flagged_ids") or [])]
            extracted_values = {
                cid: str(row.get("value"))
                for cid, row in row_map.items()
                if row.get("filled") and str(row.get("value") or "").strip()
            }
            eb_text, actions = replace_flagged_lines_with_extracted(
                cells[cell_key]["c0"]["report_text"],
                claims,
                flagged_ids,
                extracted_values,
            )
            eb_score = FA.score_report_text(eb_text, claims, SCORER_VERSION)
            eb_scores[pool][cell_key] = eb_score
            eb_actions[pool][cell_key] = actions
            replacement_counts[pool]["flagged_rows_total"] += len(actions)
            for action in actions.values():
                replacement_counts[pool]["extraction_unavailable_rows"] += int(not action["extraction_available"])
                replacement_counts[pool]["replaced_rows"] += int(action["replaced"])
                replacement_counts[pool]["restored_missing_rows"] += int(action["restored_missing"])
                replacement_counts[pool]["target_missing_rows"] += int(not action["target_present"])

    transitions_l = transition_bundle(cells, claims_by_set)
    transitions_eb: dict[str, dict[str, Any]] = {}
    for pool in EX.POOL_ORDER:
        transitions_eb[pool] = transition_bundle(cells, claims_by_set, eb_scores[pool])

    transition_maps_l = transition_row_map(transitions_l["rows"])
    transition_maps_eb = {pool: transition_row_map(transitions_eb[pool]["rows"]) for pool in EX.POOL_ORDER}

    detail_rows: list[dict[str, Any]] = []
    for source_row in extraction_rows:
        pool = str(source_row["pool"])
        set_id = str(source_row["set"])
        rep = int(source_row["rep"])
        cid = str(source_row["claim_id"])
        key = (set_id, rep)
        claims = claims_by_set[set_id]
        if cid not in {str(c["id"]) for c in claims}:
            raise ValueError("extraction claim id absent from manifest")
        c0_row = cells[key]["scores"][SCORER_VERSION]["c0"]["rows"][cid]
        pure_row = extraction_scores[pool][key]["rows"][cid]
        eb_row = eb_scores[pool][key]["rows"][cid]
        l_row = cells[key]["scores"][SCORER_VERSION]["L"]["rows"][cid]
        action = eb_actions[pool][key].get(cid)
        l_transition = transition_maps_l[(set_id, rep, cid)]
        eb_transition = transition_maps_eb[pool][(set_id, rep, cid)]
        detail_rows.append({
            "schema": ROW_SCHEMA,
            "analysis_status": ANALYSIS_STATUS_ZH,
            "rules_version": RULES_VERSION,
            "scorer_version": SCORER_VERSION,
            "pool": pool,
            "set": set_id,
            "rep": rep,
            "claim_id": cid,
            "extraction": {
                "filled": bool(source_row.get("filled")),
                "unfilled_reason": source_row.get("unfilled_reason"),
                "unfilled_detail": source_row.get("unfilled_detail"),
                "detailed_state": pure_row["detailed_state"],
                "broad_state": pure_row["broad_state"],
            },
            "c0": {
                "present": bool(c0_row["present"]),
                "filled": bool(c0_row["filled"]),
                "detailed_state": c0_row["detailed_state"],
                "broad_state": c0_row["broad_state"],
            },
            "e_b": {
                "flagged": action is not None,
                "target_present": bool(action and action["target_present"]),
                "extraction_available": bool(action and action["extraction_available"]),
                "replaced": bool(action and action["replaced"]),
                "restored_missing": bool(action and action["restored_missing"]),
                "detailed_state": eb_row["detailed_state"],
                "broad_state": eb_row["broad_state"],
                "transition_from_c0": {
                    "initial_broad": eb_transition["initial_broad"],
                    "final_broad": eb_transition["final_broad"],
                    "initial_detail": eb_transition["initial_detail"],
                    "final_detail": eb_transition["final_detail"],
                    "formal_label": eb_transition["label"],
                },
            },
            "l": {
                "detailed_state": l_row["detailed_state"],
                "broad_state": l_row["broad_state"],
                "transition_from_c0": {
                    "initial_broad": l_transition["initial_broad"],
                    "final_broad": l_transition["final_broad"],
                    "initial_detail": l_transition["initial_detail"],
                    "final_detail": l_transition["final_detail"],
                    "formal_label": l_transition["label"],
                },
            },
        })

    formal_counts = {
        arm: sum(1 for cell in cells.values() if bool(cell["scores"][SCORER_VERSION][arm]["full_correct"]))
        for arm in FORMAL_ARMS_REPORTED
    }
    expected_check = {
        arm: {
            "expected": expected,
            "recomputed": formal_counts[arm],
            "matches": formal_counts[arm] == expected,
        }
        for arm, expected in EXPECTED_FORMAL_FULL_CORRECT.items()
    }

    entity_check = entity_page_check(set_order, claims_by_set, cells)
    return {
        "set_order": set_order,
        "claims_by_set": claims_by_set,
        "cells": cells,
        "ea": {pool: finish_ea_aggregate(ea_raw[pool]) for pool in EX.POOL_ORDER},
        "eb_full_correct": {
            pool: sum(1 for key in cells if bool(eb_scores[pool][key]["full_correct"]))
            for pool in EX.POOL_ORDER
        },
        "replacement_counts": replacement_counts,
        "transitions_l": transitions_l,
        "transitions_eb": transitions_eb,
        "formal_full_correct": formal_counts,
        "expected_check": expected_check,
        "entity_page_check": entity_check,
        "detail_rows": detail_rows,
    }


def transition_output(obj: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "row_count": int(obj["row_count"]),
        "requested_transition_counts": dict(obj["requested_transition_counts"]),
        "formal_c_to_w_or_d_aggregate": int(obj["formal_transition_counts"].get("C_to_W_or_D", 0)),
    }


def summary_payload(result: Mapping[str, Any], private_rows_sha: str, private_rows_bytes: int) -> dict[str, Any]:
    entity_check = result["entity_page_check"]
    return {
        "analysis_status": ANALYSIS_STATUS_ZH,
        "task_family_scope": TASK_FAMILY_SCOPE_ZH,
        "schema": SUMMARY_SCHEMA,
        "rules_version": RULES_VERSION,
        "scorer_version": SCORER_VERSION,
        "counts": {
            "cells": EXPECTED_CELLS,
            "e_a": result["ea"],
            "e_b": {
                pool: {
                    "full_correct_cells": int(result["eb_full_correct"][pool]),
                    "full_correct_denominator_cells": EXPECTED_CELLS,
                    "full_correct_ratio": rate(int(result["eb_full_correct"][pool]), EXPECTED_CELLS),
                }
                for pool in EX.POOL_ORDER
            },
            "formal_full_correct_recomputed": {
                arm: {
                    "full_correct_cells": int(result["formal_full_correct"][arm]),
                    "full_correct_denominator_cells": EXPECTED_CELLS,
                    "full_correct_ratio": rate(int(result["formal_full_correct"][arm]), EXPECTED_CELLS),
                }
                for arm in FORMAL_ARMS_REPORTED
            },
            "expected_formal_values_check": {
                "items_checked": len(result["expected_check"]),
                "matching_count": sum(1 for row in result["expected_check"].values() if row["matches"]),
                "mismatching_count": sum(1 for row in result["expected_check"].values() if not row["matches"]),
                "expected_full_correct_cells": {arm: int(row["expected"]) for arm, row in result["expected_check"].items()},
                "recomputed_full_correct_cells": {arm: int(row["recomputed"]) for arm, row in result["expected_check"].items()},
            },
            "e_c": {
                "E-b_fetched": transition_output(result["transitions_eb"][EX.POOL_FETCHED]),
                "E-b_site_frozen": transition_output(result["transitions_eb"][EX.POOL_SITE_FROZEN]),
                "L": transition_output(result["transitions_l"]),
                "replacement_coverage": result["replacement_counts"],
            },
            "entity_page_check": entity_check,
        },
        "private_rows_sha256": private_rows_sha,
        "private_rows_bytes": int(private_rows_bytes),
    }


def ratio_text(num: int, den: int) -> str:
    r = rate(num, den)
    return "NA" if r is None else f"{r:.4f}"


def build_markdown(summary: Mapping[str, Any]) -> str:
    counts = summary["counts"]
    lines = [
        "# 事後確定性程式擷取：評分與比較帳（v1）",
        "",
        ANALYSIS_STATUS_ZH + "。",
        "",
        TASK_FAMILY_SCOPE_ZH,
        "",
        EB_METHOD_ZH,
        "",
        "評分器版本：`v2.1`；答案鍵讀法、整份全對、寬狀態與轉移定義重用 `formal_analysis.py`。未填行在整份全對中算錯。以下只有聚合計數與比例；不含答案值、實體名、頁名、題目文字或私有路徑。",
        "",
        "## E-a：純程式擷取",
        "",
        "| 頁池 | 擷取填出行／必填行 | 比例 | 填出行中正確／填出 | 比例 | 整份全對／156 | 未填原因 page_not_in_pool / table_parse_failed / ambiguous_multi_row / other |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for pool in EX.POOL_ORDER:
        row = counts["e_a"][pool]
        reasons = row["unfilled_reason_counts"]
        reason_text = " / ".join(str(reasons[k]) for k in EX.REASONS)
        lines.append(
            f"| `{pool}` | {row['filled_lines']}/{row['required_lines']} | {ratio_text(row['filled_lines'], row['required_lines'])} "
            f"| {row['correct_filled_lines']}/{row['filled_lines']} | {ratio_text(row['correct_filled_lines'], row['filled_lines'])} "
            f"| {row['full_correct_cells']}/156 | {reason_text} |"
        )
    lines.extend([
        "",
        "## E-b：程式只改被標行；正式批整份全對重算",
        "",
        "`fetched` 是主頁池定義；`site_frozen` 為另報定義。",
        "",
        "| 系列 | 整份全對／156 | 比例 |",
        "|---|---:|---:|",
    ])
    for pool in EX.POOL_ORDER:
        row = counts["e_b"][pool]
        lines.append(f"| E-b（{pool}） | {row['full_correct_cells']}/156 | {ratio_text(row['full_correct_cells'], 156)} |")
    for arm in FORMAL_ARMS_REPORTED:
        row = counts["formal_full_correct_recomputed"][arm]
        lines.append(f"| 正式批 {arm}（同程式重算） | {row['full_correct_cells']}/156 | {ratio_text(row['full_correct_cells'], 156)} |")
    expected_check = counts["expected_formal_values_check"]
    if expected_check["mismatching_count"]:
        expected_map = expected_check["expected_full_correct_cells"]
        recomputed_map = expected_check["recomputed_full_correct_cells"]
        mismatches = [
            f"{arm}={recomputed_map[arm]}（交辦預期 {expected_map[arm]}）"
            for arm in sorted(expected_map)
            if recomputed_map[arm] != expected_map[arm]
        ]
        lines.extend(["", "交辦預期與同程式重算不同的項目：" + "；".join(mismatches) + "。上表一律照同程式重算值。"])
    else:
        lines.extend(["", "L／F／A 的同程式重算值與交辦預期 119／145／87 一致。"])

    c_rows = [counts["e_c"][key] for key in ("E-b_fetched", "E-b_site_frozen", "L")]
    c_aggregate_note = (
        "本批下列各系列兩者數值相同。"
        if all(row["requested_transition_counts"]["C_to_W"] == row["formal_c_to_w_or_d_aggregate"] for row in c_rows)
        else "兩欄不同時，差額是起始正確行在後來變成空白／缺失。"
    )
    lines.extend([
        "",
        "## E-c：相對 c0 的修復帳",
        "",
        "`C_to_W` 是寬狀態恰好 C→W；`formal C→W/D` 是 `formal_analysis.py` 把起始正確、後來非正確或遺失合併的帳項。" + c_aggregate_note,
        "",
        "| 系列 | W→C | B→C | C→W | B→W | formal C→W/D | 行數 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for name, key in (("E-b（fetched）", "E-b_fetched"), ("E-b（site_frozen）", "E-b_site_frozen"), ("L（同程式重算）", "L")):
        row = counts["e_c"][key]
        tr = row["requested_transition_counts"]
        lines.append(
            f"| {name} | {tr['W_to_C']} | {tr['B_to_C']} | {tr['C_to_W']} | {tr['B_to_W']} "
            f"| {row['formal_c_to_w_or_d_aggregate']} | {row['row_count']} |"
        )
    lines.extend([
        "",
        "被標行覆蓋：",
        "",
        "| 頁池 | 被標行總數 | 擷取不到而保留原值／原缺失 | 實際換入 | 其中補回缺失行 | 被標行在初稿缺失 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for pool in EX.POOL_ORDER:
        row = counts["e_c"]["replacement_coverage"][pool]
        lines.append(
            f"| `{pool}` | {row['flagged_rows_total']} | {row['extraction_unavailable_rows']} "
            f"| {row['replaced_rows']} | {row['restored_missing_rows']} | {row['target_missing_rows']} |"
        )

    ent = counts["entity_page_check"]
    lines.extend([
        "",
        "## 實體→頁對應檢查",
        "",
        f"精確字串比對的實體→頁配對與 pinned 頁一致：{ent['same_as_pinned_entities']}/{ent['entity_page_pairs']}（{ratio_text(ent['same_as_pinned_entities'], ent['entity_page_pairs'])}）。",
        f"分類計數：exact link 但不同 pinned {ent['different_from_pinned_entities']}；無 exact link {ent['no_exact_link_entities']}；exact link 多頁歧義 {ent['ambiguous_exact_link_entities']}；index 缺失 {ent['missing_index_entities']}。r1/r2 index 雜湊不同 set 數：{ent['r1_r2_index_sha_mismatch_sets']}。",
        "",
        "## 私有逐行明細",
        "",
        f"逐行評分明細只放私有區；本檔記錄其 SHA-256：`{summary['private_rows_sha256']}`，bytes={summary['private_rows_bytes']}。",
        "",
    ])
    return "\n".join(lines)


def write_private_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> tuple[str, int]:
    payload = b"".join((json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8") for row in rows)
    sha = write_text_bytes(path, payload)
    return sha, len(payload)


def default_paths() -> tuple[Path, Path, Path, Path]:
    private_env = os.environ.get("D2_PRIVATE")
    if not private_env:
        raise SystemExit("D2_PRIVATE is required")
    private_root = Path(private_env)
    manifest = private_root / "realrev_formal_20261129" / "materials_formal_v2" / "final" / "manifest.json"
    extract_rows = private_root / "posthoc_det_extract_20261130" / "extract_v1.jsonl"
    private_rows = private_root / "posthoc_det_extract_20261130" / "score_v1_rows.jsonl"
    return manifest, extract_rows, private_rows, private_root


def main(argv: Sequence[str] | None = None) -> int:
    manifest_default, extract_default, private_rows_default, private_root_default = default_paths()
    here = Path(__file__).resolve()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private-root", type=Path, default=private_root_default)
    ap.add_argument("--manifest", type=Path, default=manifest_default)
    ap.add_argument("--extraction", type=Path, default=extract_default)
    ap.add_argument("--private-rows-out", type=Path, default=private_rows_default)
    ap.add_argument("--summary-out", type=Path, default=here.with_name("score_v1_summary.json"))
    ap.add_argument("--markdown-out", type=Path, default=here.with_name("POSTHOC_DETERMINISTIC_EXTRACT.md"))
    args = ap.parse_args(argv)

    result = compute(args.private_root, args.manifest, args.extraction)
    rows_sha, rows_bytes = write_private_rows(args.private_rows_out, result["detail_rows"])
    summary = summary_payload(result, rows_sha, rows_bytes)
    summary_sha = write_json_ordered(args.summary_out, summary)
    markdown = build_markdown(summary)
    markdown_sha = write_text_bytes(args.markdown_out, markdown.encode("utf-8"))
    print(json.dumps({
        "rules_version": RULES_VERSION,
        "scorer_version": SCORER_VERSION,
        "e_a": {
            pool: {
                "filled": result["ea"][pool]["filled_lines"],
                "required": result["ea"][pool]["required_lines"],
                "correct_filled": result["ea"][pool]["correct_filled_lines"],
                "full_correct": result["ea"][pool]["full_correct_cells"],
                "unfilled_reason_counts": result["ea"][pool]["unfilled_reason_counts"],
            }
            for pool in EX.POOL_ORDER
        },
        "e_b_full_correct": result["eb_full_correct"],
        "formal_full_correct": result["formal_full_correct"],
        "entity_page_same_as_pinned": result["entity_page_check"]["same_as_pinned_entities"],
        "entity_page_pairs": result["entity_page_check"]["entity_page_pairs"],
        "private_rows_sha256": rows_sha,
        "summary_sha256": summary_sha,
        "markdown_sha256": markdown_sha,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
