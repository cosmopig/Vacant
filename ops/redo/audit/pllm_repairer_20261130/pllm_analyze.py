#!/usr/bin/env python3
"""Scoring and analysis for the P-LLM repairer comparison.

Selection happens before this module is invoked.  This analysis module is the
only P-LLM stage that imports the frozen scorer path through formal_analysis.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from ops.redo.analysis import formal_analysis as FA  # noqa: E402
from pllm_common import (  # noqa: E402
    DatasetSpec,
    PllmError,
    fetched_page_paths,
    load_c0_report,
    load_dataset_spec,
    load_flagged_ids,
    private_base,
    rep_dir,
    sha256_file,
    utc_now,
    write_json,
)

REQUIRED_PERMUTATION_REPLICATES = 10000
REQUIRED_PERMUTATION_SEED = 20261130
REQUIRED_BOOTSTRAP_REPLICATES = 2000
REQUIRED_BOOTSTRAP_SEED = 20261129
SCORER_VERSION = "v2.1"

L_RESULTS = {
    "dev": Path("ops/redo/audit/repair_formal_20261129/results/formal_analysis.json"),
    "confirm": Path("ops/redo/audit/repair_replication_20261130/results/formal_analysis.json"),
}
P_HUMAN_SUMMARIES = {
    "dev": Path("ops/redo/audit/repair_formal_20261129/posthoc_deterministic_extract/score_v1_summary.json"),
    "confirm": Path("ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/score_v1_summary.json"),
}
FIXED_SENTENCES = {
    "positive": "模型自寫程式的修復勝過逐行重寫",
    "negative": "模型自寫程式的修復不如逐行重寫",
    "none": "沒有量到差別",
}


def check_statistical_constants() -> None:
    actual = (
        FA.PERMUTATION_REPLICATES,
        FA.PERMUTATION_SEED,
        FA.BOOTSTRAP_REPLICATES,
        FA.BOOTSTRAP_SEED,
    )
    expected = (
        REQUIRED_PERMUTATION_REPLICATES,
        REQUIRED_PERMUTATION_SEED,
        REQUIRED_BOOTSTRAP_REPLICATES,
        REQUIRED_BOOTSTRAP_SEED,
    )
    if actual != expected:
        raise PllmError(f"formal_analysis constants differ from the P-LLM preregistration: {actual!r}")


def load_existing_l(dataset_name: str, repo: Path = REPO) -> dict[tuple[str, int], dict[str, Any]]:
    path = repo / L_RESULTS[dataset_name]
    doc = json.loads(path.read_text(encoding="utf-8"))
    rows = doc.get("scorer_analyses", {}).get(SCORER_VERSION, {}).get("cell_scoring_summary", [])
    out: dict[tuple[str, int], dict[str, Any]] = {}
    for row in rows:
        arm = (row.get("arms") or {}).get("L") or {}
        out[(str(row.get("set")), int(row.get("rep")))] = {
            "full_correct": bool(arm.get("full_correct")),
            "infra_void": bool(arm.get("infra_void") or row.get("c0_infra_void")),
            "report_present": bool(arm.get("report_present")),
            "source_sha256": sha256_file(path),
        }
    return out


def load_p_human_reference(dataset_name: str, repo: Path = REPO) -> dict[str, Any]:
    path = repo / P_HUMAN_SUMMARIES[dataset_name]
    doc = json.loads(path.read_text(encoding="utf-8"))
    row = (((doc.get("counts") or {}).get("e_b") or {}).get("fetched") or {})
    return {
        "definition": "deterministic_rules_v1_E-b_fetched",
        "full_correct_cells": row.get("full_correct_cells"),
        "full_correct_denominator_cells": row.get("full_correct_denominator_cells"),
        "full_correct_ratio": row.get("full_correct_ratio"),
        "source_file_sha256": sha256_file(path),
    }


def broad_transition_counts(c0score: Mapping[str, Any], pscore: Mapping[str, Any], claims: Sequence[Mapping[str, Any]], counts: Counter) -> None:
    for claim in claims:
        cid = str(claim["id"])
        a = c0score["rows"][cid]["broad_state"]
        b = pscore["rows"][cid]["broad_state"]
        if a == "W" and b == "C":
            counts["W_to_C"] += 1
        elif a == "B" and b == "C":
            counts["B_to_C"] += 1
        elif a == "C" and b != "C":
            counts["C_to_W_or_D"] += 1
        elif a == "B" and b == "W":
            counts["B_to_W"] += 1


def correct_flagged_damage(c0score: Mapping[str, Any], pscore: Mapping[str, Any], claims: Sequence[Mapping[str, Any]],
                           flagged_ids: Sequence[str]) -> tuple[int, int]:
    flagged = set(flagged_ids)
    num = den = 0
    for claim in claims:
        cid = str(claim["id"])
        if cid not in flagged:
            continue
        if c0score["rows"][cid]["detailed_state"] == "correct":
            den += 1
            if pscore["rows"][cid]["detailed_state"] != "correct":
                num += 1
    return num, den


def read_json_if(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def analyze_group(spec: DatasetSpec, group_set: str, run_dir: Path,
                  existing_l: Mapping[tuple[str, int], Mapping[str, Any]]) -> dict[str, Any]:
    group = next((g for g in spec.groups if g.set_id == group_set), None)
    if group is None:
        raise PllmError(f"unknown group in run artifacts: {group_set}")
    claims = list(spec.claims_by_set[group_set])
    group_dir = run_dir / "groups" / group_set
    gen = read_json_if(group_dir / "generation_summary.json")
    sel = read_json_if(group_dir / "selection.json")
    if gen is None or sel is None:
        raise PllmError(f"missing generation or selection artifact for {group_set}")
    reps: dict[int, dict[str, Any]] = {}
    transition_counts: Counter = Counter()
    damage_num = damage_den = 0
    row_lock_failures = 0
    p_infra = bool(gen.get("infra_void"))
    for rep in (1, 2):
        c0_text = load_c0_report(group, rep)
        p_report_path = group_dir / "rebuilt" / f"r{rep}" / "report.md"
        lock_path = group_dir / "rebuilt" / f"r{rep}" / "row_lock.json"
        if not p_report_path.is_file() or not lock_path.is_file():
            raise PllmError(f"missing rebuilt report or row-lock artifact for {group_set} r{rep}")
        p_text = p_report_path.read_text(encoding="utf-8", errors="replace")
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        row_lock_failures += 0 if lock.get("pass") else 1
        c0score = FA.score_report_text(c0_text, claims, SCORER_VERSION)
        pscore = FA.score_report_text(p_text, claims, SCORER_VERSION)
        broad_transition_counts(c0score, pscore, claims, transition_counts)
        flagged = load_flagged_ids(group, rep)
        dn, dd = correct_flagged_damage(c0score, pscore, claims, flagged)
        damage_num += dn
        damage_den += dd
        lrow = existing_l.get((group_set, rep))
        if lrow is None:
            raise PllmError(f"missing existing L result for {group_set} r{rep}")
        reps[rep] = {
            "p_full_correct": bool(pscore["full_correct"]),
            "c0_full_correct": bool(c0score["full_correct"]),
            "l_full_correct": bool(lrow["full_correct"]),
            "p_infra_void": p_infra,
            "l_infra_void": bool(lrow["infra_void"]),
            "p_counts": dict(pscore["counts"]),
            "c0_counts": dict(c0score["counts"]),
            "row_lock_pass": bool(lock.get("pass")),
        }
    nonvoid = all(not reps[r]["p_infra_void"] and not reps[r]["l_infra_void"] for r in (1, 2))
    x = sum(int(reps[r]["p_full_correct"]) for r in (1, 2))
    y = sum(int(reps[r]["l_full_correct"]) for r in (1, 2))
    return {
        "set": group_set,
        "host": group.host,
        "reps": reps,
        "nonvoid": nonvoid,
        "x": x,
        "y": y,
        "diff": x - y,
        "infra_void": p_infra,
        "adopted": bool(sel.get("adopted")),
        "not_adopted_reason": None if sel.get("adopted") else sel.get("reason"),
        "selected_candidate_index": sel.get("selected_candidate_index"),
        "selection_denominator": sel.get("denominator"),
        "best_rate": sel.get("best_rate"),
        "row_lock_failures": row_lock_failures,
        "transition_counts": transition_counts,
        "correct_flagged_damage_num": damage_num,
        "correct_flagged_damage_den": damage_den,
    }


def sandbox_and_generation_metrics(run_dir: Path, group_ids: Sequence[str], spec: DatasetSpec | None = None) -> dict[str, Any]:
    generated = 0
    transport_failures = 0
    executable = 0
    groups_with_executable = 0
    token_keys = ("input", "output", "cache_creation", "cache_read")
    token_sums: dict[str, int] = {key: 0 for key in token_keys}
    token_known: dict[str, int] = {key: 0 for key in token_keys}
    token_unknown: dict[str, int] = {key: 0 for key in token_keys}
    group_token_rows: dict[str, Any] = {}
    for set_id in group_ids:
        gdir = run_dir / "groups" / set_id
        gen = read_json_if(gdir / "generation_summary.json") or {}
        group_executable = False
        actual_here = 0
        transport_here = 0
        gsum = {key: 0 for key in token_keys}
        gknown = {key: 0 for key in token_keys}
        gunknown = {key: 0 for key in token_keys}
        for cand in gen.get("candidates") or []:
            if cand.get("transport_failure"):
                transport_failures += 1
                transport_here += 1
                continue
            actual_here += 1
            usage = cand.get("usage") or {}
            for key in token_keys:
                val = usage.get(key)
                if isinstance(val, int):
                    token_sums[key] += val
                    token_known[key] += 1
                    gsum[key] += val
                    gknown[key] += 1
                else:
                    token_unknown[key] += 1
                    gunknown[key] += 1
        generated += actual_here
        executable_indices: set[int] = set()
        reps_to_check: tuple[int, ...] = (1, 2)
        if spec is not None:
            group = next((g for g in spec.groups if g.set_id == set_id), None)
            if group is None:
                raise PllmError(f"unknown group in execution metrics: {set_id}")
            reps_to_check = tuple(rep for rep in (1, 2) if fetched_page_paths(group, rep))
        for cand in gen.get("candidates") or []:
            if cand.get("transport_failure"):
                continue
            idx = int(cand.get("candidate_index"))
            ok_all = bool(reps_to_check)
            saw_all = bool(reps_to_check)
            for rep in reps_to_check:
                res = read_json_if(gdir / "sandbox" / f"r{rep}" / f"candidate_{idx:02d}.result.json")
                if res is None:
                    saw_all = False
                    ok_all = False
                elif not res.get("ok"):
                    ok_all = False
            if saw_all and ok_all:
                executable_indices.add(idx)
        executable += len(executable_indices)
        group_executable = bool(executable_indices)
        groups_with_executable += int(group_executable)
        gtokens = {
            key: {
                "sum": gsum[key] if gknown[key] else "UNKNOWN",
                "known_count": gknown[key],
                "unknown_count": gunknown[key],
            }
            for key in token_keys
        }
        gcache = "UNKNOWN"
        if all(isinstance(gtokens[key]["sum"], int) for key in ("input", "cache_creation", "cache_read")):
            gcache = gtokens["input"]["sum"] + gtokens["cache_creation"]["sum"] + gtokens["cache_read"]["sum"]
        group_token_rows[set_id] = {
            "generated_candidate_count": actual_here,
            "transport_failure_count": transport_here,
            "tokens": gtokens,
            "cache_inclusive_input_total": gcache,
        }
    totals = {
        key: {
            "sum": token_sums[key] if token_known[key] else "UNKNOWN",
            "known_count": token_known[key],
            "unknown_count": token_unknown[key],
        }
        for key in token_keys
    }
    cache_inclusive = "UNKNOWN"
    if all(isinstance(totals[key]["sum"], int) for key in ("input", "cache_creation", "cache_read")):
        cache_inclusive = totals["input"]["sum"] + totals["cache_creation"]["sum"] + totals["cache_read"]["sum"]
    vals = []
    for row in group_token_rows.values():
        inp = row["tokens"]["input"]["sum"]
        out = row["tokens"]["output"]["sum"]
        if isinstance(inp, int) and isinstance(out, int):
            vals.append({"input": inp, "output": out})
    per_group_summary = {}
    for key in ("input", "output"):
        arr = sorted(float(x[key]) for x in vals)
        per_group_summary[key] = {
            "min": arr[0] if arr else "UNKNOWN",
            "max": arr[-1] if arr else "UNKNOWN",
            "mean": (sum(arr) / len(arr)) if arr else "UNKNOWN",
            "groups_with_known_pair": len(arr),
        }
    return {
        "actual_generated_candidates": generated,
        "transport_failure_candidates": transport_failures,
        "executable_candidates": executable,
        "executable_rate": (executable / generated) if generated else None,
        "groups_with_at_least_one_executable": groups_with_executable,
        "group_denominator": len(group_ids),
        "token_totals": totals,
        "cache_inclusive_input_total": cache_inclusive,
        "per_group_tokens": group_token_rows,
        "per_group_token_summary": per_group_summary,
    }


def diff_distribution(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    c = Counter(float(r["diff"]) for r in rows)
    return {str(k): int(c[k]) for k in sorted(c)}


def comparison_statistics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    diffs = [float(r["diff"]) for r in rows]
    if not diffs:
        return {
            "n_groups": 0,
            "point_estimate": None,
            "diff_counts": {},
            "bootstrap_95": None,
            "permutation": None,
        }
    point = sum(diffs) / len(diffs)
    return {
        "n_groups": len(diffs),
        "point_estimate": point,
        "diff_counts": diff_distribution(rows),
        "bootstrap_95": FA.bootstrap_mean_ci(diffs),
        "permutation": FA.sign_flip_pvalue(diffs),
    }


def fixed_sentence(point: float | None, p: float | None, dataset_name: str) -> dict[str, Any]:
    if dataset_name != "confirm" or point is None or p is None:
        return {"category": None, "sentence": None, "sentence_markdown": None}
    if p < 0.05 and point >= 0.2:
        cat = "positive"
    elif p < 0.05 and point <= -0.2:
        cat = "negative"
    else:
        cat = "none"
    sentence = FIXED_SENTENCES[cat]
    return {"category": cat, "sentence": sentence, "sentence_markdown": f"**{sentence}**"}


def adoption_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    nonvoid = [r for r in rows if not r["infra_void"]]
    adopted = sum(1 for r in nonvoid if r["adopted"])
    reasons = Counter(str(r.get("not_adopted_reason")) for r in nonvoid if not r["adopted"])
    return {
        "adopted_groups": adopted,
        "non_infra_void_groups": len(nonvoid),
        "adoption_rate_nonvoid": (adopted / len(nonvoid)) if nonvoid else None,
        "adoption_rate_all_groups": (adopted / len(rows)) if rows else None,
        "not_adopted_reason_counts": dict(sorted(reasons.items())),
    }


def transition_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    total: Counter = Counter()
    for row in rows:
        total.update(row.get("transition_counts") or {})
    return {k: int(total.get(k, 0)) for k in ("W_to_C", "B_to_C", "C_to_W_or_D", "B_to_W")}


def input_hash_manifest(spec: DatasetSpec, run_dir: Path, group_ids: Sequence[str]) -> dict[str, Any]:
    files: dict[str, Any] = {}
    groups = {g.set_id: g for g in spec.groups}
    for set_id in group_ids:
        group = groups[set_id]
        for rep in (1, 2):
            rd = rep_dir(group, rep)
            for label, path in {
                "c0_report": rd / "c0" / "report.md",
                "c0_flags": rd / "c0" / "flags.json",
                "l_cell": rd / "L" / "cell.json",
                "l_report": rd / "L" / "report.md",
                "selection": run_dir / "groups" / set_id / "selection.json",
                "p_report": run_dir / "groups" / set_id / "rebuilt" / f"r{rep}" / "report.md",
            }.items():
                key = f"{set_id}/r{rep}/{label}"
                files[key] = sha256_file(path) if path.is_file() else "MISSING"
            try:
                page_hashes = {f"page_{i:02d}": sha256_file(path) for i, path in enumerate(fetched_page_paths(group, rep), 1)}
            except PllmError:
                page_hashes = {"page_pool": "MISSING"}
            files[f"{set_id}/r{rep}/fetched_page_pool"] = page_hashes
    payload = {
        "manifest": sha256_file(spec.manifest_path),
        "l_results": sha256_file(REPO / L_RESULTS[spec.name]),
        "files": files,
    }
    write_json(run_dir / "input_hash_manifest.json", payload)
    return payload


def l_time_difference_hours(spec: DatasetSpec, run_dir: Path, group_ids: Sequence[str]) -> dict[str, Any]:
    from datetime import datetime, timezone
    l_ts: list[datetime] = []
    groups = {g.set_id: g for g in spec.groups}
    for set_id in group_ids:
        for rep in (1, 2):
            path = rep_dir(groups[set_id], rep) / "L" / "cell.json"
            try:
                ts = json.loads(path.read_text(encoding="utf-8")).get("ts")
                if ts:
                    l_ts.append(datetime.fromisoformat(str(ts).replace("Z", "+00:00")))
            except Exception:
                pass
    gen = read_json_if(run_dir / "generation_aggregate.json") or {}
    p_ts_text = gen.get("generated_utc")
    try:
        p_ts = datetime.fromisoformat(str(p_ts_text).replace("Z", "+00:00")) if p_ts_text else None
    except ValueError:
        p_ts = None
    if not l_ts or p_ts is None:
        return {"hours": None, "note": "UNKNOWN"}
    reference = max(l_ts)
    return {
        "hours": (p_ts - reference).total_seconds() / 3600.0,
        "l_reference": "max L cell timestamp in analyzed groups",
        "p_reference": "P-LLM generation aggregate timestamp",
    }


def analyze_dataset(spec: DatasetSpec, run_dir: Path, *, public_out: Path | None = None,
                    private_out: Path | None = None, repo: Path = REPO) -> dict[str, Any]:
    check_statistical_constants()
    existing_l = load_existing_l(spec.name, repo)
    group_ids = sorted((p.name for p in (run_dir / "groups").iterdir() if p.is_dir()), key=lambda x: (int(x.split("_")[-1]) if x.startswith("set_") and x.split("_")[-1].isdigit() else 10**9, x))
    rows: list[dict[str, Any]] = []
    harness_errors: list[str] = []
    for set_id in group_ids:
        try:
            rows.append(analyze_group(spec, set_id, run_dir, existing_l))
        except Exception as exc:
            harness_errors.append(f"{set_id}:{type(exc).__name__}")
    batch_invalid = bool(harness_errors) or any(r["row_lock_failures"] for r in rows)
    paired = [r for r in rows if r["nonvoid"]]
    stats = comparison_statistics(paired) if not batch_invalid else {
        "n_groups": 0, "point_estimate": None, "diff_counts": {}, "bootstrap_95": None, "permutation": None,
    }
    sentence = fixed_sentence(stats["point_estimate"], ((stats.get("permutation") or {}).get("p")), spec.name) if not batch_invalid else {"category": None, "sentence": None, "sentence_markdown": None}
    exec_metrics = sandbox_and_generation_metrics(run_dir, group_ids, spec)
    adopt = adoption_metrics(rows)
    transitions = transition_totals(rows)
    damage_num = sum(int(r["correct_flagged_damage_num"]) for r in rows)
    damage_den = sum(int(r["correct_flagged_damage_den"]) for r in rows)
    hashes = input_hash_manifest(spec, run_dir, group_ids)
    public = {
        "schema": "vacant.pllm_repairer_analysis/1",
        "dataset": spec.name,
        "generated_utc": utc_now(),
        "analysis_program_sha256": sha256_file(Path(__file__).resolve()),
        "scorer_version": SCORER_VERSION,
        "batch_invalid": batch_invalid,
        "harness_error_count": len(harness_errors),
        "harness_error_types": sorted({x.split(":", 1)[1] for x in harness_errors}),
        "groups_in_run": len(group_ids),
        "paired_groups": len(paired) if not batch_invalid else 0,
        "excluded_groups": len(rows) - len(paired),
        "comparison": stats,
        "fixed_sentence": sentence,
        "execution": exec_metrics,
        "adoption": adopt,
        "row_lock": {
            "groups_with_failure": sum(1 for r in rows if r["row_lock_failures"]),
            "failed_reports": sum(int(r["row_lock_failures"]) for r in rows),
            "reports_checked": len(rows) * 2,
        },
        "repair_damage_account": transitions,
        "correct_flagged_lines_changed_wrong": {
            "num": damage_num,
            "den": damage_den,
            "rate": (damage_num / damage_den) if damage_den else None,
            "note": "not_applicable_zero_denominator" if damage_den == 0 else None,
        },
        "p_human_upper_reference": load_p_human_reference(spec.name, repo),
        "input_hash_manifest_sha256": sha256_file(run_dir / "input_hash_manifest.json"),
        "time_difference_from_l": l_time_difference_hours(spec, run_dir, group_ids),
    }
    private = {
        "public_summary": public,
        "group_rows": [
            {k: v for k, v in r.items() if k != "transition_counts"}
            | {"transition_counts": dict(r["transition_counts"])}
            for r in rows
        ],
        "harness_errors": harness_errors,
        "input_hash_manifest": hashes,
    }
    if private_out is not None:
        write_json(private_out, private)
    if public_out is not None:
        write_json(public_out, public)
    return {"public": public, "private": private}


def render_markdown(public: Mapping[str, Any]) -> str:
    comp = public["comparison"]
    lines = [
        "# P-LLM repairer analysis summary",
        "",
        f"- dataset: `{public['dataset']}`",
        f"- batch_invalid: `{public['batch_invalid']}`",
        f"- groups in run / paired / excluded: {public['groups_in_run']} / {public['paired_groups']} / {public['excluded_groups']}",
        f"- point estimate (P-LLM − L): {comp.get('point_estimate')}",
        f"- diff counts: `{json.dumps(comp.get('diff_counts'), sort_keys=True)}`",
        f"- permutation: `{json.dumps(comp.get('permutation'), ensure_ascii=False, sort_keys=True)}`",
        f"- bootstrap 95%: `{json.dumps(comp.get('bootstrap_95'), ensure_ascii=False, sort_keys=True)}`",
        f"- executable candidates: {public['execution']['executable_candidates']}/{public['execution']['actual_generated_candidates']}",
        f"- adopted groups: {public['adoption']['adopted_groups']}/{public['adoption']['non_infra_void_groups']} non-void",
        f"- row-lock failed reports: {public['row_lock']['failed_reports']}/{public['row_lock']['reports_checked']}",
        f"- repair/damage account: `{json.dumps(public['repair_damage_account'], ensure_ascii=False, sort_keys=True)}`",
        f"- correct flagged lines changed wrong: {public['correct_flagged_lines_changed_wrong']['num']}/{public['correct_flagged_lines_changed_wrong']['den']}",
    ]
    sent = public.get("fixed_sentence") or {}
    if sent.get("sentence_markdown"):
        lines += ["", sent["sentence_markdown"]]
    lines += ["", "Development-set output is tuning evidence only; it is not confirmatory evidence." if public["dataset"] == "dev" else ""]
    return "\n".join(x for x in lines if x != "") + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("dev", "confirm"), required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--private-root", type=Path)
    ap.add_argument("--public-out", type=Path)
    ap.add_argument("--private-out", type=Path)
    ap.add_argument("--markdown-out", type=Path)
    args = ap.parse_args(argv)
    root = private_base(args.private_root)
    spec = load_dataset_spec(args.set, root)
    run_dir = root / "pllm_repairer_20261130" / args.set / args.run_id
    result = analyze_dataset(
        spec,
        run_dir,
        public_out=args.public_out,
        private_out=args.private_out or (run_dir / "analysis_private.json"),
    )
    if args.markdown_out:
        args.markdown_out.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_out.write_text(render_markdown(result["public"]), encoding="utf-8")
    pub = result["public"]
    print(json.dumps({
        "batch_invalid": pub["batch_invalid"],
        "paired_groups": pub["paired_groups"],
        "point_estimate": pub["comparison"].get("point_estimate"),
        "fixed_sentence": pub["fixed_sentence"],
        "executable_rate": pub["execution"].get("executable_rate"),
        "adoption": pub["adoption"],
        "row_lock": pub["row_lock"],
    }, ensure_ascii=False, indent=1))
    return 1 if pub["batch_invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
