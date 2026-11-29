#!/usr/bin/env python3
"""Frozen formal-batch analysis for the local-repair experiment.

This program is the analysis half of the pre-registered blinding rule.  Its
statistical methods are fixed in source: there are no command-line switches for
choosing estimands, tests, seeds, thresholds, outcome sentences, or sensitivity
rules.  Inputs are the completed wave roots and the final materials manifest;
outputs contain counts, rates, labels, and hashes only, never candidate values,
answer values, entity names, or prompt text.

Mechanical definitions fixed here
=================================

* Arms are A, S (runner directory TB), L, R, F.  For each group and arm,
  ``x ∈ {0,1,2}`` is the number of the group's two initial-draft cells whose
  final report is entirely correct.
* Denominator table (decision M4):
  - c0 infra-void makes the whole ``(group, rep)`` cell void for every arm;
  - an arm-specific infra-void excludes that cell only from comparisons
    involving that arm;
  - non-infra missing or partial reports are scored as written on disk (missing
    lines are wrong for the whole-report endpoint);
  - uncaught harness exceptions or missing harness artifacts are fail-closed
    and mark the entire batch invalid.
* Main analysis unit: a group whose two reps are non-void in both compared
  arms.  Sensitivities are fixed as (a) void-as-zero and (b) nonvoid fraction.
* Detector table: input files are ``c0/report.md``, ``c0/flags.json`` and
  ``L/cell.json``; join key ``(set, rep, claim_id)``; flag field is membership
  in ``L/cell.json:c0_flagged_ids``; verdict field is the scorer verdict of the
  same c0 line.  Filled lines only enter the correct/wrong denominator; blank
  and parse-error lines are counted separately.  D1/D2/D3 overlap counts are
  reported without deduplication.
* Transition states for E1–E4: C = correct; W = filled but non-correct
  (``wrong``, ``wrong_incomplete``, or ``parse_error``); B = blank/missing.
  ``C→W/D`` means C followed by either W or B (D is deletion/loss of a filled
  answer, not a separate initial state).  ``B→W``, ``B→C`` and ``W→C`` use the
  same three states.  The narrower strict-wrong and format-completion split is
  reported separately from the initial detailed verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(REPO / "ops" / "d2") not in sys.path:
    sys.path.insert(0, str(REPO / "ops" / "d2"))

import expT_feedback as FB  # noqa: E402
from ops.redo.analysis.c0_fetch_tokens import analyze_c0_dir  # noqa: E402
from ops.redo.repair_materials.scorer_v2 import compare_answer_v2  # noqa: E402

ARMS: dict[str, str] = {"A": "A", "S": "TB", "L": "L", "R": "R", "F": "F"}
ARM_ORDER = tuple(ARMS)
REPS = (1, 2)
PRIMARY_SCORER = "v2.1"
SENSITIVITY_SCORER = "v2"
SCORER_VERSIONS = (PRIMARY_SCORER, SENSITIVITY_SCORER)
BOOTSTRAP_REPLICATES = 2000
BOOTSTRAP_SEED = 20261129
PERMUTATION_REPLICATES = 10000
PERMUTATION_SEED = 20261130
HOLM_ALPHA = 0.05
MIN_EFFECT_PER_GROUP = 0.2
VOID_HIGH_FRACTION = 0.10
FORMAL_ROOT_RE = re.compile(r"^repairformal_w\d{2}_q9_(1003|1004)$")
PILOT2C_ROOT_RE = re.compile(r"^repairpilot2c_q9_(1003|1004)$")
UNCaught_ERROR_RE = re.compile(r"\bERROR\b")

# The five outcome sentences are frozen here and must be emitted verbatim by
# the report renderer.  They deliberately avoid "no effect" and "equivalent".
FIXED_SENTENCE_PARTS = {
    "significant_reverse": (
        "在正式批 N={n} 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 {d:+.2f}／組"
        "（95% 區間 [{l:+.2f}, {u:+.2f}]，Holm 校正後 p＝{p:.4f}）；"
        "在此方法與信心水準下，區間上界為 {u:+.2f}／組。"
        "L 顯著低於 S；局部修復在此批方向為反，不判定 L 有效。"
    ),
    "significant_positive_below_threshold": (
        "在正式批 N={n} 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 {d:+.2f}／組"
        "（95% 區間 [{l:+.2f}, {u:+.2f}]，Holm 校正後 p＝{p:.4f}）；"
        "在此方法與信心水準下，區間上界為 {u:+.2f}／組。"
        "效果方向為正且達統計判定，但點估計未達事前最小有意義量 +0.2／組；不判定 L 有效。"
    ),
    "positive_undecided": (
        "在正式批 N={n} 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 {d:+.2f}／組"
        "（95% 區間 [{l:+.2f}, {u:+.2f}]，Holm 校正後 p＝{p:.4f}）；"
        "在此方法與信心水準下，區間上界為 {u:+.2f}／組。"
        "效果點估計為正，但統計判定未過；沒有量到差別／未定。"
    ),
    "near_zero_undecided": (
        "在正式批 N={n} 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 {d:+.2f}／組"
        "（95% 區間 [{l:+.2f}, {u:+.2f}]，Holm 校正後 p＝{p:.4f}）；"
        "在此方法與信心水準下，區間上界為 {u:+.2f}／組。"
        "點估計不為正且統計判定未過；沒有量到差別／未定；這不是效果為零或兩臂一樣的證明。"
    ),
    "pass": (
        "在正式批 N={n} 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 {d:+.2f}／組"
        "（95% 區間 [{l:+.2f}, {u:+.2f}]，Holm 校正後 p＝{p:.4f}）；"
        "在此方法與信心水準下，區間上界為 {u:+.2f}／組。"
        "符合事前兩條通過規則：Holm 校正後 p<0.05，且點估計至少 +0.2／組；L 有效。"
    ),
}
REPLICATION_SENTENCE = "依事前規則授權獨立複製批。"
VOID_HIGH_SENTENCE = "作廢比例高。"
E5_SECOND_REVISION_CONCLUSION = (
    "在已有一份找過頁的初稿的前提下，一開始就給片段不比局部修復差、也不比它貴，"
    "閉環修復在此任務上不是必要。"
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def write_json(path: Path, payload: Any) -> str:
    data = (json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean of empty sequence")
    return sum(values) / len(values)


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    """Linear-interpolation percentile, fixed for bootstrap confidence intervals."""
    if not sorted_values:
        raise ValueError("percentile of empty sequence")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = (len(sorted_values) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac)


_BOOTSTRAP_INDEX_CACHE: dict[int, list[list[int]]] = {}
_PERMUTATION_SIGN_CACHE: dict[int, list[list[int]]] = {}


def bootstrap_indices(n: int) -> list[list[int]]:
    """Fixed group-resampling indices; one RNG stream per sample size, reused everywhere."""
    if n <= 0:
        raise ValueError("bootstrap sample size must be positive")
    if n not in _BOOTSTRAP_INDEX_CACHE:
        rng = random.Random(BOOTSTRAP_SEED)
        _BOOTSTRAP_INDEX_CACHE[n] = [
            [rng.randrange(n) for _ in range(n)]
            for _ in range(BOOTSTRAP_REPLICATES)
        ]
    return _BOOTSTRAP_INDEX_CACHE[n]


def permutation_signs(n: int) -> list[list[int]]:
    """Fixed sign-flip streams; one RNG stream per sample size, reused everywhere."""
    if n <= 0:
        raise ValueError("permutation sample size must be positive")
    if n not in _PERMUTATION_SIGN_CACHE:
        rng = random.Random(PERMUTATION_SEED)
        _PERMUTATION_SIGN_CACHE[n] = [
            [1 if rng.randrange(2) == 0 else -1 for _ in range(n)]
            for _ in range(PERMUTATION_REPLICATES)
        ]
    return _PERMUTATION_SIGN_CACHE[n]


def bootstrap_mean_ci(values: Sequence[float]) -> dict[str, Any]:
    vals = [float(x) for x in values]
    n = len(vals)
    reps = []
    for indices in bootstrap_indices(n):
        reps.append(sum(vals[i] for i in indices) / n)
    reps.sort()
    return {
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
        "method": "group-level nonparametric percentile bootstrap; linear interpolation",
        "lower": _percentile(reps, 0.025),
        "upper": _percentile(reps, 0.975),
    }


def sign_flip_pvalue(differences: Sequence[float]) -> dict[str, Any]:
    diffs = [float(x) for x in differences]
    n = len(diffs)
    observed = mean(diffs)
    threshold = abs(observed) - 1e-12
    extreme = 0
    for signs in permutation_signs(n):
        stat = sum(s * d for s, d in zip(signs, diffs)) / n
        if abs(stat) >= threshold:
            extreme += 1
    return {
        "replicates": PERMUTATION_REPLICATES,
        "seed": PERMUTATION_SEED,
        "method": "two-sided group-level sign-flip permutation; inclusive ties; Monte Carlo plus-one correction",
        "observed_mean": observed,
        "p": (extreme + 1) / (PERMUTATION_REPLICATES + 1),
    }


def holm_adjusted(pvalues: Mapping[str, float]) -> dict[str, float]:
    ordered = sorted(pvalues.items(), key=lambda kv: (kv[1], kv[0]))
    m = len(ordered)
    out: dict[str, float] = {}
    running = 0.0
    for idx, (name, pval) in enumerate(ordered):
        adj = min(1.0, (m - idx) * pval)
        running = max(running, adj)
        out[name] = running
    return out


def answer_for(claim: Mapping[str, Any]) -> dict[str, Any]:
    ans = claim.get("answer") or {}
    return {"kind": ans.get("kind"), "components": ans.get("components") or {}}


def detailed_state(verdict: str | None, filled: bool) -> str:
    if not filled:
        return "blank"
    return str(verdict or "parse_error")


def broad_state(detailed: str) -> str:
    if detailed == "correct":
        return "C"
    if detailed == "blank":
        return "B"
    return "W"


def score_report_text(text: str, claims: Sequence[Mapping[str, Any]], scorer_version: str) -> dict[str, Any]:
    parsed = FB.parse_report_lines(text, claims)
    rows: dict[str, dict[str, Any]] = {}
    counts: Counter[str] = Counter()
    for claim in claims:
        cid = str(claim["id"])
        info = parsed[cid]
        value = info.get("value")
        filled = value is not None and str(value).strip() != ""
        verdict = None
        if filled:
            verdict = str(compare_answer_v2(answer_for(claim), str(value), scorer_version=scorer_version).get("verdict"))
        detail = detailed_state(verdict, filled)
        counts[detail] += 1
        rows[cid] = {
            "claim_id": cid,
            "filled": filled,
            "present": bool(info.get("present")),
            "verdict": verdict,
            "detailed_state": detail,
            "broad_state": broad_state(detail),
            "_value": value,
        }
    lines_total = len(claims)
    return {
        "rows": rows,
        "counts": {k: int(counts.get(k, 0)) for k in ("correct", "wrong", "wrong_incomplete", "parse_error", "blank")},
        "missing_lines": sum(1 for row in rows.values() if not row["present"]),
        "filled_lines": sum(1 for row in rows.values() if row["filled"]),
        "full_correct": int(counts.get("correct", 0)) == lines_total,
        "lines_total": lines_total,
    }


def root_shape_and_host(root: Path) -> tuple[str, str]:
    name = root.name
    m = FORMAL_ROOT_RE.fullmatch(name)
    if m:
        return "formal", m.group(1)
    m = PILOT2C_ROOT_RE.fullmatch(name)
    if m:
        return "pilot2c_program_path_test_only", m.group(1)
    raise ValueError(f"root name does not match the frozen formal/path-test shapes: {name}")


def _read_required_json(path: Path, label: str, harness_errors: list[str]) -> dict[str, Any]:
    if not path.is_file():
        harness_errors.append(f"missing_{label}")
        return {}
    try:
        obj = load_json(path)
    except Exception:
        harness_errors.append(f"malformed_{label}")
        return {}
    if not isinstance(obj, dict):
        harness_errors.append(f"nonobject_{label}")
        return {}
    return obj


def _claim_line_map(text: str, claims: Sequence[Mapping[str, Any]]) -> dict[str, str | None]:
    keys = []
    for claim in claims:
        key = str(claim["template_line"]).rstrip().rstrip(":").rstrip()
        keys.append((str(claim["id"]), key))
    out: dict[str, str | None] = {cid: None for cid, _ in keys}
    for line in text.splitlines():
        stripped = line.strip()
        for cid, key in keys:
            if out[cid] is None and stripped.startswith(key):
                out[cid] = line
                break
    return out


def audit_row_locks(rep_dir: Path, arm_dir: Path, c0_text: str, claims: Sequence[Mapping[str, Any]], cell_doc: Mapping[str, Any]) -> dict[str, Any]:
    """Mechanically compare locked lines round-by-round.

    A restore error is a byte difference in a line that was not in that round's
    trigger set.  Unauthorized attempts recorded in row_lock.json are not
    restore errors; they are reported separately by the runner.
    """
    rounds_meta = list(cell_doc.get("rounds") or [])
    errors = 0
    checked_rounds = 0
    missing_round_artifacts = 0
    previous_text = c0_text
    for meta in rounds_meta:
        round_idx = int(meta.get("round") or checked_rounds + 1)
        round_dir = arm_dir / f"round_{round_idx}"
        report_path = round_dir / "report.md"
        if not report_path.is_file():
            missing_round_artifacts += 1
            continue
        current_text = report_path.read_text(encoding="utf-8", errors="replace")
        targets = {str(x) for x in (meta.get("trigger_flagged_ids") or [])}
        before = _claim_line_map(previous_text, claims)
        after = _claim_line_map(current_text, claims)
        for claim in claims:
            cid = str(claim["id"])
            if cid in targets:
                continue
            if before.get(cid) != after.get(cid):
                errors += 1
        checked_rounds += 1
        previous_text = current_text
    return {
        "restore_errors": errors,
        "checked_rounds": checked_rounds,
        "missing_round_artifacts": missing_round_artifacts,
    }


def load_rep_cell(root: Path, host: str, set_id: str, rep: int, rep_dir: Path, claims: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    harness_errors: list[str] = []
    c0_dir = rep_dir / "c0"
    c0_done = _read_required_json(c0_dir / "done.json", "c0_done_json", harness_errors)
    c0_flags = _read_required_json(c0_dir / "flags.json", "c0_flags_json", harness_errors)
    c0_infra = bool(c0_done.get("infra_void"))
    c0_report_path = c0_dir / "report.md"
    c0_report_present = c0_report_path.is_file()
    c0_text = c0_report_path.read_text(encoding="utf-8", errors="replace") if c0_report_present else ""

    arms: dict[str, dict[str, Any]] = {}
    for arm, dirname in ARMS.items():
        adir = rep_dir / dirname
        cell_doc = _read_required_json(adir / "cell.json", f"{arm}_cell_json", harness_errors)
        done_doc = _read_required_json(adir / "done.json", f"{arm}_done_json", harness_errors)
        report_path = adir / "report.md"
        report_present = report_path.is_file()
        report_text = report_path.read_text(encoding="utf-8", errors="replace") if report_present else ""
        own_infra = bool(cell_doc.get("infra_void") or done_doc.get("infra_void"))
        row_lock_enabled = cell_doc.get("row_lock_enabled")
        unauthorized_edit_rounds = cell_doc.get("unauthorized_edit_rounds")
        unauthorized_edits_total = cell_doc.get("unauthorized_edits_total")
        snippets_located_count = cell_doc.get("snippets_located_count")
        if arm in {"L", "R"}:
            if not isinstance(row_lock_enabled, bool):
                harness_errors.append(f"missing_or_invalid_{arm}_row_lock_enabled")
            if not isinstance(unauthorized_edit_rounds, list):
                harness_errors.append(f"missing_or_invalid_{arm}_unauthorized_edit_rounds")
            if type(unauthorized_edits_total) is not int:
                harness_errors.append(f"missing_or_invalid_{arm}_unauthorized_edits_total")
        if arm == "F" and type(snippets_located_count) is not int:
            harness_errors.append("missing_or_invalid_F_snippets_located_count")
        row_lock = {"restore_errors": 0, "checked_rounds": 0, "missing_round_artifacts": 0}
        if arm in {"L", "R"} and not own_infra and not c0_infra and report_present:
            row_lock = audit_row_locks(rep_dir, adir, c0_text, claims, cell_doc)
            if row_lock["missing_round_artifacts"]:
                harness_errors.append(f"missing_{arm}_round_report")
        arms[arm] = {
            "arm": arm,
            "dirname": dirname,
            "cell_doc": cell_doc,
            "done_doc": done_doc,
            "own_infra_void": own_infra,
            "infra_void": bool(c0_infra or own_infra),
            "report_present": report_present,
            "report_text": report_text,
            "used_tokens_total": cell_doc.get("used_tokens_total"),
            "row_lock_enabled": row_lock_enabled if isinstance(row_lock_enabled, bool) else None,
            "unauthorized_edit_rounds": list(unauthorized_edit_rounds) if isinstance(unauthorized_edit_rounds, list) else [],
            "unauthorized_edit_rounds_count": len(unauthorized_edit_rounds) if isinstance(unauthorized_edit_rounds, list) else None,
            "unauthorized_edits_total": unauthorized_edits_total if type(unauthorized_edits_total) is int else 0,
            "snippets_located_count": snippets_located_count if type(snippets_located_count) is int else None,
            "row_lock": row_lock,
        }

    return {
        "set": set_id,
        "rep": rep,
        "host": host,
        "root_name": root.name,
        "path": rep_dir,
        "c0": {
            "done_doc": c0_done,
            "flags": c0_flags,
            "infra_void": c0_infra,
            "report_present": c0_report_present,
            "report_text": c0_text,
        },
        "arms": arms,
        "harness_errors": harness_errors,
    }


def load_manifest(manifest_path: Path) -> tuple[list[str], dict[str, list[dict[str, Any]]], dict[str, Any]]:
    manifest = load_json(manifest_path)
    sets = []
    claims_by_set: dict[str, list[dict[str, Any]]] = {}
    for entry in manifest.get("sets") or []:
        set_id = str(entry.get("set") or "")
        if not set_id or set_id in claims_by_set:
            raise ValueError("manifest has missing or duplicate set id")
        claims = list(entry.get("claims") or [])
        if not claims:
            raise ValueError("manifest set has no claims")
        sets.append(set_id)
        claims_by_set[set_id] = claims
    if not sets:
        raise ValueError("manifest has no sets")
    return sets, claims_by_set, manifest


def scan_cells(roots: Sequence[Path], expected_sets: Sequence[str], claims_by_set: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any]:
    harness_errors: list[str] = []
    warnings: list[str] = []
    root_infos = []
    located: dict[tuple[str, int], tuple[Path, str, Path]] = {}
    shapes = set()
    expected_set_set = set(expected_sets)
    for root in roots:
        root = Path(root).expanduser().resolve()
        try:
            shape, host = root_shape_and_host(root)
        except ValueError:
            harness_errors.append("root_name_shape_error")
            continue
        shapes.add(shape)
        if not root.is_dir():
            harness_errors.append("missing_root")
            continue
        log_path = root / "runner.log"
        uncaught = 0
        if log_path.is_file():
            uncaught = len(UNCaught_ERROR_RE.findall(log_path.read_text(encoding="utf-8", errors="replace")))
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
            if set_id not in expected_set_set or rep not in REPS:
                harness_errors.append("unexpected_cell_in_wave_root")
                continue
            key = (set_id, rep)
            if key in located:
                harness_errors.append("duplicate_cell_across_roots")
                continue
            located[key] = (root, host, rep_dir)

    cells: dict[tuple[str, int], dict[str, Any]] = {}
    for set_id in expected_sets:
        for rep in REPS:
            key = (set_id, rep)
            if key not in located:
                harness_errors.append("missing_assigned_cell")
                continue
            root, host, rep_dir = located[key]
            cell = load_rep_cell(root, host, set_id, rep, rep_dir, claims_by_set[set_id])
            harness_errors.extend(cell["harness_errors"])
            cells[key] = cell
    if len(shapes) > 1:
        harness_errors.append("mixed_root_name_shapes")
    input_shape = sorted(shapes)[0] if len(shapes) == 1 else "mixed_or_invalid"
    return {
        "cells": cells,
        "harness_errors": sorted(harness_errors),
        "error_counts": dict(Counter(harness_errors)),
        "root_infos": root_infos,
        "input_shape": input_shape,
        "warnings": warnings,
    }


def score_cells(cells: Mapping[tuple[str, int], dict[str, Any]], claims_by_set: Mapping[str, list[dict[str, Any]]], scorer_version: str) -> None:
    for (set_id, _rep), cell in cells.items():
        claims = claims_by_set[set_id]
        cell.setdefault("scores", {})[scorer_version] = {
            "c0": score_report_text(cell["c0"]["report_text"], claims, scorer_version),
            **{
                arm: score_report_text(arm_obj["report_text"], claims, scorer_version)
                for arm, arm_obj in cell["arms"].items()
            },
        }


def cell_arm_void(cell: Mapping[str, Any], arm: str) -> bool:
    return bool(cell["arms"][arm]["infra_void"])


def c0_void(cell: Mapping[str, Any]) -> bool:
    return bool(cell["c0"]["infra_void"])


def group_main_rows(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    set_order: Sequence[str],
    scorer_version: str,
    arm_x: str,
    arm_y: str,
) -> dict[str, Any]:
    rows = []
    excluded_groups = []
    excluded_reps = 0
    for set_id in set_order:
        rep_rows = []
        group_excluded = []
        for rep in REPS:
            cell = cells.get((set_id, rep))
            if cell is None:
                group_excluded.append(rep)
                continue
            void = cell_arm_void(cell, arm_x) or cell_arm_void(cell, arm_y)
            if void:
                group_excluded.append(rep)
                continue
            score = cell["scores"][scorer_version]
            rep_rows.append({
                "rep": rep,
                "x": int(bool(score[arm_x]["full_correct"])),
                "y": int(bool(score[arm_y]["full_correct"])),
                "host": cell["host"],
            })
        if group_excluded:
            excluded_reps += len(group_excluded)
            excluded_groups.append({"set": set_id, "void_reps": len(group_excluded)})
            continue
        x = sum(r["x"] for r in rep_rows)
        y = sum(r["y"] for r in rep_rows)
        hosts = sorted({r["host"] for r in rep_rows})
        rows.append({
            "set": set_id,
            "x": x,
            "y": y,
            "diff": x - y,
            "host": hosts[0] if len(hosts) == 1 else "mixed",
        })
    return {"rows": rows, "excluded_groups": excluded_groups, "excluded_rep_count": excluded_reps}


def sensitivity_rows(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    set_order: Sequence[str],
    scorer_version: str,
    arm_x: str,
    arm_y: str,
    method: str,
) -> dict[str, Any]:
    rows = []
    excluded_groups = []
    for set_id in set_order:
        values: dict[str, float] = {}
        for arm, key in ((arm_x, "x"), (arm_y, "y")):
            total = 0
            correct = 0
            for rep in REPS:
                cell = cells.get((set_id, rep))
                if cell is None:
                    continue
                if method == "void_as_zero":
                    total += 1
                    if not cell_arm_void(cell, arm):
                        correct += int(bool(cell["scores"][scorer_version][arm]["full_correct"]))
                elif method == "nonvoid_fraction":
                    if not cell_arm_void(cell, arm):
                        total += 1
                        correct += int(bool(cell["scores"][scorer_version][arm]["full_correct"]))
                else:
                    raise ValueError(f"unknown sensitivity method {method}")
            if method == "void_as_zero":
                values[key] = float(correct)
            elif total:
                values[key] = correct / total
        if "x" not in values or "y" not in values:
            excluded_groups.append({"set":set_id, "reason": "no_nonvoid_cell_in_compared_arm"})
            continue
        host_values = sorted({cells[(set_id, rep)]["host"] for rep in REPS if (set_id, rep) in cells})
        rows.append({
            "set": set_id,
            "x": values["x"],
            "y": values["y"],
            "diff": values["x"] - values["y"],
            "host": host_values[0] if len(host_values) == 1 else "mixed",
        })
    return {"rows": rows, "excluded_groups": excluded_groups}


def tie_key(comparison: str, set_id: str) -> str:
    return hashlib.sha256(f"{comparison}|{set_id}|formal-sensitivity-tie".encode("utf-8")).hexdigest()


def leave_top_two_sensitivity(rows: Sequence[Mapping[str, Any]], comparison: str) -> dict[str, Any]:
    diffs = [float(r["diff"]) for r in rows]
    if not diffs:
        return {"applicable": False, "reason": "no_rows"}
    observed = mean(diffs)
    if observed > 0:
        contributions = [(float(r["diff"]), str(r["set"])) for r in rows if float(r["diff"]) > 0]
        direction = "positive"
    elif observed < 0:
        contributions = [(-float(r["diff"]), str(r["set"])) for r in rows if float(r["diff"]) < 0]
        direction = "negative"
    else:
        return {
            "applicable": False,
            "reason": "observed_direction_zero",
            "rule": "same-direction groups are positive diffs when the observed mean is positive and negative diffs when it is negative; no group is removed at exactly zero observed mean",
        }
    contributions.sort(key=lambda item: (-item[0], tie_key(comparison, item[1]), item[1]))
    remove = {set_id for _contrib, set_id in contributions[:2]}
    kept = [r for r in rows if str(r["set"]) not in remove]
    out = {
        "applicable": True,
        "direction": direction,
        "removed_count": len(remove),
        "removed_set_key_sha256": sorted(hashlib.sha256(x.encode("utf-8")).hexdigest() for x in remove),
        "tie_rule": "sort by same-direction contribution descending; ties by sha256(comparison|set_id|formal-sensitivity-tie), then set id",
        "kept_groups": len(kept),
    }
    if kept:
        kept_diffs = [float(r["diff"]) for r in kept]
        out["point_estimate"] = mean(kept_diffs)
        out["bootstrap_95"] = bootstrap_mean_ci(kept_diffs)
    return out


def comparison_stats(rows: Sequence[Mapping[str, Any]], comparison: str) -> dict[str, Any]:
    if not rows:
        return {"n_groups": 0, "not_computable": True}
    diffs = [float(r["diff"]) for r in rows]
    out = {
        "n_groups": len(rows),
        "point_estimate": mean(diffs),
        "diff_counts": {str(k): v for k, v in sorted(Counter(diffs).items())},
        "bootstrap_95": bootstrap_mean_ci(diffs),
        "permutation": sign_flip_pvalue(diffs),
        "leave_top_two_same_direction": leave_top_two_sensitivity(rows, comparison),
    }
    return out


def detector_rows(cells: Mapping[tuple[str, int], dict[str, Any]], claims_by_set: Mapping[str, list[dict[str, Any]]], scorer_version: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rows: list[dict[str, Any]] = []
    integrity_mismatches = 0
    missing_flag_artifacts = 0
    for (set_id, rep), cell in sorted(cells.items()):
        claims = claims_by_set[set_id]
        c0_score = cell["scores"][scorer_version]["c0"]
        flags_by_claim = cell["c0"]["flags"].get("flags_by_claim") or {}
        ldoc = cell["arms"]["L"]["cell_doc"]
        actual_flags = {str(x) for x in (ldoc.get("c0_flagged_ids") or [])}
        missing_flag_artifact = "c0_flagged_ids" not in ldoc
        if missing_flag_artifact:
            missing_flag_artifacts += 1
        recomputed_flags = set()
        row_part = []
        for claim in claims:
            cid = str(claim["id"])
            srow = c0_score["rows"][cid]
            filled = bool(srow["filled"])
            value = srow.get("_value")
            d1 = not filled
            d2 = bool(FB.check_claim_structure(claim, value))
            base_entry = flags_by_claim.get(cid) or {}
            d3 = bool(base_entry.get("F1") and filled)
            recomputed = bool(d1 or d2 or d3)
            if recomputed:
                recomputed_flags.add(cid)
            flagged = cid in actual_flags
            verdict = srow["verdict"] if filled else None
            row_part.append({
                "set": set_id,
                "rep": rep,
                "host": cell["host"],
                "claim_id": cid,
                "filled": filled,
                "verdict": verdict,
                "m1_flag": flagged,
                "D1": d1,
                "D2": d2,
                "D3": d3,
            })
        round_metas = list(ldoc.get("rounds") or [])
        first_trigger = None
        if round_metas:
            first_trigger = {str(x) for x in (round_metas[0].get("trigger_flagged_ids") or [])}
        if recomputed_flags != actual_flags or (first_trigger is not None and first_trigger != actual_flags):
            integrity_mismatches += 1
        rows.extend(row_part)
    return rows, {"detector_integrity_mismatch_cells": integrity_mismatches, "missing_flag_artifact_cells": missing_flag_artifacts}


def _rate(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def _frac(num: int, den: int) -> dict[str, Any]:
    return {"num": num, "den": den, "rate": _rate(num, den)}


def detector_aggregate(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    def scope(scoped: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        filled = [r for r in scoped if r["filled"]]
        blank = [r for r in scoped if not r["filled"]]
        parse_error = [r for r in filled if r["verdict"] == "parse_error"]
        eval_rows = [r for r in filled if r["verdict"] in {"correct", "wrong", "wrong_incomplete"}]
        wrong = [r for r in eval_rows if r["verdict"] in {"wrong", "wrong_incomplete"}]
        correct = [r for r in eval_rows if r["verdict"] == "correct"]
        fw = sum(1 for r in wrong if r["m1_flag"])
        fc = sum(1 for r in correct if r["m1_flag"])
        cross_ok = (fw * len(correct)) >= (2 * fc * len(wrong))
        combo_counts: Counter[str] = Counter()
        combo_counts_filled: Counter[str] = Counter()
        for row in scoped:
            names = [name for name in ("D1", "D2", "D3") if row[name]]
            key = "+".join(names) if names else "none"
            combo_counts[key] += 1
            if row["filled"]:
                combo_counts_filled[key] += 1
        by_type = {}
        for name in ("D1", "D2", "D3"):
            type_rows = [r for r in scoped if r[name]]
            type_filled = [r for r in type_rows if r["filled"] and r["verdict"] != "parse_error"]
            flagged_filled = [r for r in type_filled if r["m1_flag"]]
            wrong_flagged = [r for r in flagged_filled if r["verdict"] in {"wrong", "wrong_incomplete"}]
            flagged_class = [r for r in type_rows if r["m1_flag"]]
            noncorrect_flagged = [
                r for r in flagged_class
                if (not r["filled"]) or r["verdict"] != "correct"
            ]
            by_type[name] = {
                "rows": len(type_rows),
                "filled_rows_in_gate_denominator": len(type_filled),
                "flagged_filled_rows_in_gate_denominator": len(flagged_filled),
                "wrong_rows_among_flagged": len(wrong_flagged),
                "flagged_rows_in_e3_denominator": len(flagged_class),
                "noncorrect_rows_among_flagged": len(noncorrect_flagged),
                "flag_internal_wrong_rate": _rate(len(noncorrect_flagged), len(flagged_class)),
                "flag_internal_wrong_rate_denominator": "all rows flagged in this D class; blank/missing, wrong, wrong_incomplete, and parse_error count as noncorrect for E3",
                "overlap_note": "rows with multiple D classes are counted in every class they belong to",
            }
        return {
            "rows_total": len(scoped),
            "filled_rows": len(filled),
            "blank_rows_excluded": len(blank),
            "parse_error_rows_excluded": len(parse_error),
            "wrong_rows": len(wrong),
            "correct_rows": len(correct),
            "wrong_rows_flagged": _frac(fw, len(wrong)),
            "correct_rows_flagged": _frac(fc, len(correct)),
            "rate_ratio_cross_multiplication_rule": "wrong_flagged*correct_rows >= 2*correct_flagged*wrong_rows",
            "rate_ratio_at_least_two": bool(cross_ok),
            "d_overlap_counts_all_rows": dict(sorted(combo_counts.items())),
            "d_overlap_counts_filled_rows": dict(sorted(combo_counts_filled.items())),
            "by_flag_class": by_type,
        }

    overall = scope(list(rows))
    wrong_rows = int(overall["wrong_rows"])
    wrong_hit = int(overall["wrong_rows_flagged"]["num"])
    gate = {
        "wrong_rows_at_least_20": wrong_rows >= 20,
        "wrong_flag_rate_at_least_50pct": (wrong_hit / wrong_rows) >= 0.5 if wrong_rows else False,
        "wrong_hit_rate_at_least_2x_correct_flag_rate": bool(overall["rate_ratio_at_least_two"]),
    }
    gate["passed"] = all(gate.values())
    by_host = {host: scope([r for r in rows if r["host"] == host]) for host in sorted({str(r["host"]) for r in rows})}
    return {
        "input_spec": {
            "input_files": ["<cell>/c0/report.md", "<cell>/c0/flags.json", "<cell>/L/cell.json"],
            "join_key": "(set, rep, claim_id)",
            "flag_field": "claim_id membership in L/cell.json:c0_flagged_ids; first-round trigger_flagged_ids must agree when present; D1/D2/D3 are recomputed for integrity",
            "verdict_field": "scorer verdict of the same c0 report line",
            "denominator": "filled lines only; blank and parse_error lines are counted separately and excluded",
        },
        "overall": overall,
        "by_host": by_host,
        "gate": gate,
        "gate_threshold": "wrong rows >=20 and wrong-row flagged rate >=50% and wrong-row flagged rate >=2x correct-row flagged rate",
    }


def transition_analysis(cells: Mapping[tuple[str, int], dict[str, Any]], claims_by_set: Mapping[str, list[dict[str, Any]]], scorer_version: str) -> dict[str, Any]:
    labels = ["B_to_C", "B_to_W", "B_to_B", "W_to_C", "W_to_W", "W_to_B", "C_to_C", "C_to_W_or_D"]
    out: dict[str, Any] = {}
    rows_by_arm: dict[str, list[dict[str, Any]]] = {"L": [], "R": []}
    for arm in ("L", "R"):
        counts: Counter[str] = Counter()
        detail_counts: Counter[str] = Counter()
        strict_wrong_to_correct = 0
        format_completion_to_correct = 0
        blank_to_correct = 0
        initial_strict_wrong = 0
        initial_format_completion = 0
        initial_blank = 0
        unauthorized_edits = 0
        restore_errors = 0
        cells_used = 0
        for (set_id, rep), cell in sorted(cells.items()):
            if cell_arm_void(cell, arm):
                continue
            cells_used += 1
            claims = claims_by_set[set_id]
            c0score = cell["scores"][scorer_version]["c0"]
            ascore = cell["scores"][scorer_version][arm]
            unauthorized_edits += int(cell["arms"][arm]["unauthorized_edits_total"])
            restore_errors += int(cell["arms"][arm]["row_lock"]["restore_errors"])
            for claim in claims:
                cid = str(claim["id"])
                a = c0score["rows"][cid]
                b = ascore["rows"][cid]
                sa = a["broad_state"]
                sb = b["broad_state"]
                if sa == "C" and sb == "C":
                    label = "C_to_C"
                elif sa == "C":
                    label = "C_to_W_or_D"
                elif sa == "B" and sb == "C":
                    label = "B_to_C"
                elif sa == "B" and sb == "W":
                    label = "B_to_W"
                elif sa == "B":
                    label = "B_to_B"
                elif sa == "W" and sb == "C":
                    label = "W_to_C"
                elif sa == "W" and sb == "B":
                    label = "W_to_B"
                else:
                    label = "W_to_W"
                counts[label] += 1
                initial_detail = a["detailed_state"]
                final_detail = b["detailed_state"]
                detail_counts[f"{initial_detail}_to_{final_detail}"] += 1
                if initial_detail == "wrong":
                    initial_strict_wrong += 1
                    if final_detail == "correct":
                        strict_wrong_to_correct += 1
                if initial_detail in {"wrong_incomplete", "parse_error"}:
                    initial_format_completion += 1
                    if final_detail == "correct":
                        format_completion_to_correct += 1
                if initial_detail == "blank":
                    initial_blank += 1
                    if final_detail == "correct":
                        blank_to_correct += 1
                rows_by_arm[arm].append({
                    "set": set_id,
                    "rep": rep,
                    "host": cell["host"],
                    "claim_id": cid,
                    "initial_broad": sa,
                    "final_broad": sb,
                    "initial_detail": initial_detail,
                    "final_detail": final_detail,
                    "label": label,
                })
        out[arm] = {
            "cells_used": cells_used,
            "transition_counts": {k: int(counts.get(k, 0)) for k in labels},
            "detailed_transition_counts": dict(sorted(detail_counts.items())),
            "strict_wrong_to_correct": {"num": strict_wrong_to_correct, "den": initial_strict_wrong, "rate": _rate(strict_wrong_to_correct, initial_strict_wrong)},
            "format_completion_to_correct": {"num": format_completion_to_correct, "den": initial_format_completion, "rate": _rate(format_completion_to_correct, initial_format_completion)},
            "blank_to_correct": {"num": blank_to_correct, "den": initial_blank, "rate": _rate(blank_to_correct, initial_blank)},
            "unauthorized_edit_attempts_intercepted": unauthorized_edits,
            "row_lock_restore_errors": restore_errors,
        }
    out["_rows_by_arm"] = rows_by_arm
    return out


def e3_repair_rates(detector_row_list: Sequence[Mapping[str, Any]], transition_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    # Join detector rows and L transitions on the fixed key.  The repair-rate
    # numerator uses the narrower wrong-line definition wrong+wrong_incomplete;
    # parse_error remains in the format-completion split, not here.
    det = {(r["set"], r["rep"], r["claim_id"]): r for r in detector_row_list}
    out: dict[str, Any] = {}
    for dtype in ("all", "D1", "D2", "D3"):
        flagged_den = flagged_num = all_den = all_num = 0
        for tr in transition_rows:
            key = (tr["set"], tr["rep"], tr["claim_id"])
            dr = det.get(key)
            if dr is None:
                continue
            if dtype != "all" and not dr[dtype]:
                continue
            if tr["initial_detail"] not in {"wrong", "wrong_incomplete"}:
                continue
            fixed = tr["final_detail"] == "correct"
            all_den += 1
            all_num += int(fixed)
            if dr["m1_flag"]:
                flagged_den += 1
                flagged_num += int(fixed)
        out[dtype] = {
            "flagged_filled_wrong_repair_rate": _frac(flagged_num, flagged_den),
            "all_c0_wrong_repair_rate_descriptive": _frac(all_num, all_den),
        }
    return out


def host_stratified(main_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    out = {}
    for host in sorted({str(r["host"]) for r in main_rows}):
        rows = [r for r in main_rows if r["host"] == host]
        diffs = [float(r["diff"]) for r in rows]
        out[host] = {
            "n_groups": len(rows),
            "point_estimate_descriptive": mean(diffs) if diffs else None,
            "diff_counts": {str(k): v for k, v in sorted(Counter(diffs).items())},
        }
    return out


def pairwise_cell_indices(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    set_order: Sequence[str],
    arm_x: str,
    arm_y: str,
) -> list[tuple[str, int]]:
    out = []
    for set_id in set_order:
        for rep in REPS:
            cell = cells.get((set_id, rep))
            if cell is not None and not cell_arm_void(cell, arm_x) and not cell_arm_void(cell, arm_y):
                out.append((set_id, rep))
    return out


def e5_analysis(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    set_order: Sequence[str],
    scorer_version: str,
) -> dict[str, Any]:
    pair_keys = pairwise_cell_indices(cells, set_order, "F", "L")
    f_full = 0
    l_full = 0
    ratios_by_group: dict[str, list[float]] = defaultdict(list)
    cost_missing = []
    token_rows = 0
    for set_id, rep in pair_keys:
        cell = cells[(set_id, rep)]
        score = cell["scores"][scorer_version]
        f_full += int(bool(score["F"]["full_correct"]))
        l_full += int(bool(score["L"]["full_correct"]))
        f_own = cell["arms"]["F"]["used_tokens_total"]
        l_total = cell["arms"]["L"]["used_tokens_total"]
        fetch = analyze_c0_dir(cell["path"] / "c0", set_id, rep)
        c0_fetch = fetch.get("c0_fetch_tokens")
        if f_own is None or l_total in (None, 0) or c0_fetch is None:
            cost_missing.append({"set": set_id, "rep": rep, "reasons": list(fetch.get("reasons") or [])})
            continue
        ratio = (float(f_own) + float(c0_fetch)) / float(l_total)
        ratios_by_group[set_id].append(ratio)
        token_rows += 1
    group_ratios = []
    incomplete_groups = []
    for set_id in set_order:
        expected = sum(1 for key in pair_keys if key[0] == set_id)
        got = len(ratios_by_group.get(set_id) or [])
        if expected and got == expected:
            group_ratios.append(mean(ratios_by_group[set_id]))
        elif expected:
            incomplete_groups.append(set_id)
    cost_evaluable = bool(pair_keys) and not cost_missing and not incomplete_groups and len(group_ratios) > 0
    cost_ci = bootstrap_mean_ci(group_ratios) if group_ratios else None
    cost_upper = cost_ci["upper"] if cost_ci else None
    accuracy_leg = f_full >= l_full
    cost_leg = bool(cost_evaluable and cost_upper is not None and cost_upper <= 1.0)
    conclusion = bool(accuracy_leg and cost_leg)
    return {
        "revision": "E5 second revision (ratio/bootstrap form), explicitly not the annex first revision",
        "accuracy_leg": {"f_full_correct_count": f_full, "l_full_correct_count": l_full, "holds": accuracy_leg},
        "cost_leg": {
            "paired_cells": len(pair_keys),
            "cost_computable_cells": token_rows,
            "cost_missing_cells": len(cost_missing),
            "group_mean_ratios_used": len(group_ratios),
            "evaluable": cost_evaluable,
            "bootstrap_95": cost_ci,
            "upper_at_most_1": cost_leg if cost_evaluable else None,
            "unit": "token",
            "formula": "per-cell (F used_tokens_total + same-cell c0_fetch_tokens) / L used_tokens_total; mean within group; group-level mean bootstrap",
        },
        "both_legs_hold": conclusion,
        "conclusion_sentence_if_both_hold": E5_SECOND_REVISION_CONCLUSION if conclusion else None,
        "missing_cost_cells": cost_missing,
    }


def full_counts_for_comparison(pair: Mapping[str, Any], x_first=True) -> tuple[int, int]:
    return sum(int(r["x"]) for r in pair["rows"]), sum(int(r["y"]) for r in pair["rows"])


def analyze_version(
    cells: Mapping[tuple[str, int], dict[str, Any]],
    set_order: Sequence[str],
    claims_by_set: Mapping[str, list[dict[str, Any]]],
    scorer_version: str,
    n_manifest: int,
) -> dict[str, Any]:
    score_cells(cells, claims_by_set, scorer_version)
    pairs = {}
    raw_stats = {}
    for name, (x, y) in {"L-S": ("L", "S"), "L-R": ("L", "R")}.items():
        pairs[name] = group_main_rows(cells, set_order, scorer_version, x, y)
        raw_stats[name] = comparison_stats(pairs[name]["rows"], name)
    pvals = {name: raw_stats[name]["permutation"]["p"] for name in raw_stats if raw_stats[name].get("n_groups")}
    holm = holm_adjusted(pvals) if len(pvals) == 2 else {}
    for name in raw_stats:
        if name in holm:
            raw_stats[name]["holm_adjusted_p"] = holm[name]
        raw_stats[name]["excluded_groups"] = len(pairs[name]["excluded_groups"])
        raw_stats[name]["excluded_group_fraction_of_manifest_n"] = len(pairs[name]["excluded_groups"]) / n_manifest
        raw_stats[name]["void_exclusion_high"] = (len(pairs[name]["excluded_groups"]) / n_manifest) > VOID_HIGH_FRACTION
        raw_stats[name]["host_stratified_descriptive"] = host_stratified(pairs[name]["rows"])

    sensitivities: dict[str, Any] = {}
    for method in ("void_as_zero", "nonvoid_fraction"):
        sensitivities[method] = {}
        for name, (x, y) in {"L-S": ("L", "S"), "L-R": ("L", "R")}.items():
            rows_obj = sensitivity_rows(cells, set_order, scorer_version, x, y, method)
            sensitivities[method][name] = comparison_stats(rows_obj["rows"], f"{name}|{method}")
            sensitivities[method][name]["excluded_groups"] = len(rows_obj["excluded_groups"])

    det_rows, det_integrity = detector_rows(cells, claims_by_set, scorer_version)
    detector = detector_aggregate(det_rows)
    detector.update(det_integrity)
    transitions = transition_analysis(cells, claims_by_set, scorer_version)
    transition_rows_l = transitions.pop("_rows_by_arm")["L"]
    e3_rates = e3_repair_rates(det_rows, transition_rows_l)

    ls_x, ls_y = full_counts_for_comparison(pairs["L-S"])
    lr_x, lr_y = full_counts_for_comparison(pairs["L-R"])
    lt = transitions["L"]["transition_counts"]
    rt = transitions["R"]["transition_counts"]
    l_damage = lt["C_to_W_or_D"] + lt["B_to_W"]
    l_repair = lt["B_to_C"] + lt["W_to_C"]
    e_rules = {
        "E1": {
            "verbatim_rule": "條件 E1（修訂：L 對 S 須至少差兩格才淘汰）：L 的整份全對數 full_report_success_count(L) <= full_report_success_count(S) - 2 ⇒ 淘汰 L，不進正式批次。",
            "mechanical_definition": "counts are summed over main nonvoid L/S comparison cells; non-infra missing reports count as not full-correct",
            "full_report_success_count_L": ls_x,
            "full_report_success_count_S": ls_y,
            "triggered": ls_x <= ls_y - 2,
        },
        "E2": {
            "verbatim_rule": "條件 E2（L 修復／損壞帳淨值門檻）：L 的損壞行數多於修復行數（相對共享初稿 c0：C→W/D + B→W > B→C + W→C）⇒ 淘汰 L，不進正式批次。",
            "mechanical_definition": "C=correct; W=filled non-correct including parse_error; B=blank/missing; D in C→W/D is final blank/missing after an initial correct filled line",
            "damage_C_to_W_or_D": lt["C_to_W_or_D"],
            "damage_B_to_W": lt["B_to_W"],
            "repair_B_to_C": lt["B_to_C"],
            "repair_W_to_C": lt["W_to_C"],
            "triggered": l_damage > l_repair,
        },
        "E3": {
            "verbatim_rule": "條件 E3（修訂：判定器錯率按類分層）：任一類 M1 旗標內錯率 <30% ⇒ 該類在正式批次只描述、不進主分析；全部類都 <30% 才淘汰 M1。有填錯行修復率仍逐類報告：除原分母（被標有填錯行）外，另報分母＝c0 全部錯行（含沒被標的；「錯行」沿用第六節 v2 定義）的版本；這個另報版本只描述。L 或 R 任一格出現鎖行還原失誤（未標行與 c0 不符 > 0）⇒ 屬 harness 缺陷，立刻停案修程式、本批作廢。",
            "mechanical_definition": "classes are D1/D2/D3 with overlaps counted in every class; wrong-line repair uses initial wrong+wrong_incomplete only; parse_error is reported in format completion",
            "flag_internal_wrong_rates_by_class": detector["overall"]["by_flag_class"],
            "all_classes_below_30pct": all(
                (detector["overall"]["by_flag_class"][d]["flag_internal_wrong_rate"] is not None)
                and detector["overall"]["by_flag_class"][d]["flag_internal_wrong_rate"] < 0.30
                for d in ("D1", "D2", "D3")
            ),
            "repair_rates": e3_rates,
            "row_lock_restore_errors_L": transitions["L"]["row_lock_restore_errors"],
            "row_lock_restore_errors_R": transitions["R"]["row_lock_restore_errors"],
            "row_lock_restore_fault": (transitions["L"]["row_lock_restore_errors"] + transitions["R"]["row_lock_restore_errors"]) > 0,
        },
        "E4": {
            "verbatim_rule": "條件 E4（R 臂機制對照：判定器須勝過同數隨機挑行）：L 的整份全對數不高於分層隨機同送行數對照 R（full_report_success_count(L) <= full_report_success_count(R)），且 L 的有填錯行修復數不高於 R（W→C(L) <= W→C(R)）⇒ 現行無答案判定器（M1）未提供勝過隨機挑行的訊號，淘汰現行 M1 判定器，不進正式批次。",
            "mechanical_definition": "full counts use main nonvoid L/R comparison cells; W→C uses the broad transition state W=filled non-correct",
            "full_report_success_count_L": lr_x,
            "full_report_success_count_R": lr_y,
            "filled_wrong_repair_count_L": lt["W_to_C"],
            "filled_wrong_repair_count_R": rt["W_to_C"],
            "triggered": (lr_x <= lr_y) and (lt["W_to_C"] <= rt["W_to_C"]),
        },
        "E5": e5_analysis(cells, set_order, scorer_version),
    }

    return {
        "scorer_version": scorer_version,
        "cell_scoring_summary": cell_scoring_summary(cells, scorer_version),
        "main_comparisons": raw_stats,
        "sensitivity_analyses": sensitivities,
        "detector_gate_first": detector,
        "transitions": transitions,
        "e_rules": e_rules,
        "pair_inclusion": {
            name: {
                "included_groups": len(pairs[name]["rows"]),
                "excluded_groups": len(pairs[name]["excluded_groups"]),
                "excluded_rep_count": pairs[name]["excluded_rep_count"],
            }
            for name in pairs
        },
    }


def classify_main_sentence(point: float, holm_p: float) -> str:
    if holm_p < HOLM_ALPHA and point >= MIN_EFFECT_PER_GROUP:
        return "pass"
    if holm_p < HOLM_ALPHA and point < 0:
        return "significant_reverse"
    if holm_p < HOLM_ALPHA:
        return "significant_positive_below_threshold"
    if point > 0:
        return "positive_undecided"
    return "near_zero_undecided"


def fixed_sentence(category: str, *, n: int, point: float, lower: float, upper: float, holm_p: float, void_high: bool) -> str:
    sentence = FIXED_SENTENCE_PARTS[category].format(n=n, d=point, l=lower, u=upper, p=holm_p)
    if category == "positive_undecided" and point >= MIN_EFFECT_PER_GROUP:
        sentence += REPLICATION_SENTENCE
    if void_high:
        sentence += VOID_HIGH_SENTENCE
    return sentence


def cell_scoring_summary(cells: Mapping[tuple[str, int], dict[str, Any]], scorer_version: str) -> list[dict[str, Any]]:
    """Value-free per-cell scoring table required by the frozen denominator rules."""
    out = []
    for (set_id, rep), cell in sorted(cells.items()):
        row = {
            "set": set_id,
            "rep": rep,
            "host": cell["host"],
            "root_name": cell["root_name"],
            "c0_infra_void": c0_void(cell),
            "arms": {},
        }
        for arm in ARM_ORDER:
            obj = cell["arms"][arm]
            score = cell["scores"][scorer_version][arm]
            row["arms"][arm] = {
                "infra_void": bool(obj["infra_void"]),
                "own_infra_void": bool(obj["own_infra_void"]),
                "report_present": bool(obj["report_present"]),
                "full_correct": bool(score["full_correct"]),
                "verdict_counts": score["counts"],
                "missing_lines": score["missing_lines"],
                "filled_lines": score["filled_lines"],
                "used_tokens_total": obj["used_tokens_total"],
                "row_lock_enabled": obj["row_lock_enabled"],
                "unauthorized_edit_rounds_count": obj["unauthorized_edit_rounds_count"],
                "unauthorized_edits_total": obj["unauthorized_edits_total"],
                "snippets_located_count": obj["snippets_located_count"],
            }
        out.append(row)
    return out


def denominator_table(cells: Mapping[tuple[str, int], dict[str, Any]], set_order: Sequence[str]) -> dict[str, Any]:
    c0_void_cells = sum(1 for c in cells.values() if c0_void(c))
    own_arm_void = Counter()
    any_arm_void = Counter()
    missing_reports = Counter()
    partial_reports = Counter()
    row_lock_errors = 0
    for cell in cells.values():
        for arm in ARM_ORDER:
            obj = cell["arms"][arm]
            if obj["own_infra_void"]:
                own_arm_void[arm] += 1
            if obj["infra_void"]:
                any_arm_void[arm] += 1
            if not obj["infra_void"]:
                if not obj["report_present"]:
                    missing_reports[arm] += 1
                elif PRIMARY_SCORER in cell.get("scores", {}) and cell["scores"][PRIMARY_SCORER][arm]["missing_lines"] > 0:
                    partial_reports[arm] += 1
            row_lock_errors += int(obj["row_lock"]["restore_errors"])
    groups_c0 = sorted({set_id for (set_id, _rep), cell in cells.items() if c0_void(cell)})
    return {
        "manifest_n_groups": len(set_order),
        "assigned_cells": len(cells),
        "c0_infra_void_cells": c0_void_cells,
        "groups_with_any_c0_infra_void": len(groups_c0),
        "single_arm_infra_void_cells_excluding_c0_cause": dict(sorted(own_arm_void.items())),
        "arm_void_cells_including_c0_cause": dict(sorted(any_arm_void.items())),
        "noninfra_missing_report_cells": dict(sorted(missing_reports.items())),
        "noninfra_partial_report_cells": dict(sorted(partial_reports.items())),
        "noninfra_missing_or_partial_rule": "scored as found on disk; missing lines are wrong for whole-report scoring and are never treated as infra void",
        "uncaught_harness_exception_rule": "any uncaught harness exception or missing harness artifact marks the whole batch invalid fail-closed",
        "row_lock_restore_errors": row_lock_errors,
    }


def build_markdown(result: Mapping[str, Any]) -> str:
    primary = result["scorer_analyses"][PRIMARY_SCORER]
    lines = [
        "# Formal local-repair batch analysis (frozen program output)",
        "",
        f"- batch_invalid: `{result['batch_invalid']}`",
        f"- input_shape: `{result['input_shape']}`",
        f"- manifest groups N: `{result['manifest_n_groups']}`",
        f"- detector gate passed (primary): `{primary['detector_gate_first']['gate']['passed']}`",
        "",
        "## Fixed main sentence",
        "",
    ]
    if result.get("fixed_main_sentence"):
        lines.append(result["fixed_main_sentence"])
    else:
        lines.append("批次作廢或主比較不可計算；不輸出五類結論句。")
    lines.extend(["", "## Main comparisons (primary scorer v2.1)", ""])
    for name, stats in primary["main_comparisons"].items():
        lines.append(
            f"- {name}: n={stats.get('n_groups')}, point={stats.get('point_estimate')}, "
            f"Holm p={stats.get('holm_adjusted_p')}, excluded={stats.get('excluded_groups')}"
        )
    lines.extend(["", "No candidate values, answer values, entity names, prompts, or private paths are included.", ""])
    return "\n".join(lines)


def analyze_formal(roots: Sequence[Path], manifest_path: Path) -> dict[str, Any]:
    set_order, claims_by_set, manifest = load_manifest(manifest_path)
    scanned = scan_cells(roots, set_order, claims_by_set)
    cells = scanned["cells"]
    analyses = {}
    for version in SCORER_VERSIONS:
        analyses[version] = analyze_version(cells, set_order, claims_by_set, version, len(set_order))

    harness_error_counts = dict(Counter(scanned["harness_errors"]))
    detector_mismatch_count = sum(analyses[v]["detector_gate_first"]["detector_integrity_mismatch_cells"] for v in (PRIMARY_SCORER,))
    missing_flag_artifact_count = sum(analyses[v]["detector_gate_first"]["missing_flag_artifact_cells"] for v in (PRIMARY_SCORER,))
    row_lock_fault = bool(analyses[PRIMARY_SCORER]["e_rules"]["E3"]["row_lock_restore_fault"])
    if detector_mismatch_count:
        harness_error_counts["detector_integrity_mismatch"] = harness_error_counts.get("detector_integrity_mismatch", 0) + detector_mismatch_count
    if missing_flag_artifact_count:
        harness_error_counts["missing_flag_artifact"] = harness_error_counts.get("missing_flag_artifact", 0) + missing_flag_artifact_count
    if row_lock_fault:
        harness_error_counts["row_lock_restore_fault"] = harness_error_counts.get("row_lock_restore_fault", 0) + 1
    batch_invalid = bool(harness_error_counts)

    primary = analyses[PRIMARY_SCORER]
    ls = primary["main_comparisons"]["L-S"]
    fixed = None
    category = None
    replication_authorized = False
    if not batch_invalid and ls.get("n_groups") and "holm_adjusted_p" in ls:
        point = float(ls["point_estimate"])
        hp = float(ls["holm_adjusted_p"])
        category = classify_main_sentence(point, hp)
        fixed = fixed_sentence(
            category,
            n=len(set_order),
            point=point,
            lower=float(ls["bootstrap_95"]["lower"]),
            upper=float(ls["bootstrap_95"]["upper"]),
            holm_p=hp,
            void_high=bool(ls["void_exclusion_high"]),
        )
        replication_authorized = category == "positive_undecided" and point >= MIN_EFFECT_PER_GROUP

    result = {
        "schema": "vacant.redo.formal_analysis/1",
        "generated_utc": utc_now(),
        "analysis_program_sha256": sha256_file(Path(__file__).resolve()),
        "input_shape": scanned["input_shape"],
        "program_path_test_only": scanned["input_shape"] == "pilot2c_program_path_test_only",
        "inputs": {
            "roots": [{"root_name": r["root_name"], "host": r["host"], "shape": r["shape"]} for r in scanned["root_infos"]],
            "manifest_sha256": sha256_file(manifest_path),
            "scorer_primary": PRIMARY_SCORER,
            "scorer_parallel": SENSITIVITY_SCORER,
        },
        "method": {
            "bootstrap": {"replicates": BOOTSTRAP_REPLICATES, "seed": BOOTSTRAP_SEED, "report_only_not_decision": True},
            "permutation": {"replicates": PERMUTATION_REPLICATES, "seed": PERMUTATION_SEED},
            "holm_family": ["L-S", "L-R"],
            "alpha": HOLM_ALPHA,
            "minimum_effect_per_group": MIN_EFFECT_PER_GROUP,
            "l_effective_rule": "(i) Holm-adjusted p<0.05 for L-S and (ii) L-S point estimate >= +0.2/group; bootstrap interval is reported but not a decision condition",
        },
        "manifest_n_groups": len(set_order),
        "batch_invalid": batch_invalid,
        "harness_error_counts": dict(sorted(harness_error_counts.items())),
        "denominator_table": denominator_table(cells, set_order),
        "scorer_analyses": analyses,
        "fixed_main_sentence_category": category,
        "fixed_main_sentence": fixed,
        "independent_replication_authorized": replication_authorized,
        "detector_gate_interpretation_first": primary["detector_gate_first"]["gate"]["passed"],
        "v2_parallel_note": "v2 is computed with the same fixed resampling streams whenever the comparison group count is the same; v2.1 remains primary",
    }
    return result


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--roots", type=Path, nargs="+", required=True, help="completed wave root directories")
    ap.add_argument("--manifest", type=Path, required=True, help="final materials manifest.json")
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args(argv)

    result = analyze_formal(args.roots, args.manifest)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_sha = write_json(args.out_dir / "formal_analysis.json", result)
    md = build_markdown(result)
    md_path = args.out_dir / "formal_analysis.md"
    md_path.write_text(md, encoding="utf-8")
    print(json.dumps({
        "formal_analysis_json": str(args.out_dir / "formal_analysis.json"),
        "formal_analysis_json_sha256": json_sha,
        "formal_analysis_md": str(md_path),
        "formal_analysis_py_sha256": result["analysis_program_sha256"],
        "batch_invalid": result["batch_invalid"],
        "program_path_test_only": result["program_path_test_only"],
    }, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
