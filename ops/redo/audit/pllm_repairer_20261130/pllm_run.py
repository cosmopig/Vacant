#!/usr/bin/env python3
"""P-LLM pipeline controller.

The confirmation-set lock is mechanical: confirm runs are refused unless the
preregistration text is frozen, FROZEN_PARAMS.json exists, and its parameters
exactly match this invocation.  Development runs append aggregate-only tuning
records; no answer values or row values are written to public audit files.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
REPO = HERE.parents[3]

from pllm_analyze import analyze_dataset, render_markdown  # noqa: E402
from pllm_common import (  # noqa: E402
    PllmError,
    claim_row_labels,
    fetched_page_paths,
    load_c0_report,
    load_dataset_spec,
    load_flagged_ids,
    private_base,
    sha256_file,
    utc_now,
    write_json,
)
from pllm_generate import generate_dataset, load_endpoint_config, read_current_model_state, resolve_run_dir, usage_totals  # noqa: E402
from pllm_rebuild import rebuild_report  # noqa: E402
from pllm_sandbox import CPU_LIMIT_S, MEMORY_LIMIT_BYTES, WALL_CLOCK_LIMIT_S, run_candidate, run_sandbox_selftest, sandbox_summary  # noqa: E402
from pllm_select import select_candidate  # noqa: E402

AUDIT_DIR = REPO / "ops" / "redo" / "audit" / "pllm_repairer_20261130"
PREREG_PATH = REPO / "decisions" / "prereg" / "PREREG_20261130_PLLM_REPAIRER_DRAFT.md"
FROZEN_PARAMS_PATH = AUDIT_DIR / "FROZEN_PARAMS.json"


def prereg_status_is_frozen(text: str) -> bool:
    for line in text.splitlines():
        # 2026-12-01 fix: skip section headings such as "## 〇、文件狀態與效力"; only the status bullet counts
        if "文件狀態" not in line or line.lstrip().startswith("#"):
            continue
        normalized = line.replace("*", "").replace(" ", "")
        return "文件狀態：凍結" in normalized
    return False


def confirm_lock_error(prereg_text: str, frozen_doc: Mapping[str, Any] | None,
                       *, k: int, temperature: float, tau: float, prompt_version: str,
                       groups: Sequence[str]) -> str | None:
    if not prereg_status_is_frozen(prereg_text):
        return "preregistration status is not frozen"
    if frozen_doc is None:
        return "FROZEN_PARAMS.json is missing"
    expected = {
        "k": int(k),
        "temperature": float(temperature),
        "tau": float(tau),
        "prompt_version": str(prompt_version),
    }
    for key, value in expected.items():
        if frozen_doc.get(key) != value:
            return f"frozen parameter mismatch: {key}"
    frozen_groups = frozen_doc.get("groups")
    if groups:
        if sorted(map(str, frozen_groups or [])) != sorted(groups):
            return "frozen parameter mismatch: groups"
    elif frozen_groups not in (None, [], "all"):
        return "frozen parameter mismatch: groups"
    return None


def check_confirm_lock(args: argparse.Namespace) -> None:
    groups = parse_groups(args.groups)
    frozen = None
    if FROZEN_PARAMS_PATH.is_file():
        try:
            frozen = json.loads(FROZEN_PARAMS_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            frozen = None
    err = confirm_lock_error(
        PREREG_PATH.read_text(encoding="utf-8"),
        frozen,
        k=args.k,
        temperature=args.temperature,
        tau=args.tau,
        prompt_version=args.prompt_version,
        groups=groups,
    )
    if err:
        raise PllmError("confirmation-set lock refused execution: " + err)


def parse_groups(text: str) -> list[str]:
    return sorted({x.strip() for x in text.split(",") if x.strip()})


def parse_reuse_runs(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.split(","):
        run_id = raw.strip()
        if not run_id:
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id):
            raise PllmError(f"invalid reuse run id: {run_id}")
        if run_id in out:
            raise PllmError(f"duplicate reuse run id: {run_id}")
        out.append(run_id)
    return out


def index_reuse_runs(spec, private_root: Path, run_ids: Sequence[str], requested_groups: Sequence[str]) -> dict[str, Path]:
    """Map each reused group to its unique source run directory."""
    requested = set(requested_groups)
    seen: dict[str, str] = {}
    selected: dict[str, Path] = {}
    known = set(spec.set_order)
    for run_id in run_ids:
        src = resolve_run_dir(spec.name, run_id, private_root)
        if not src.is_dir():
            raise PllmError(f"reuse run does not exist: {run_id}")
        cfg_path = src / "run_config_private.json"
        if cfg_path.is_file():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if cfg.get("dataset") not in (None, spec.name):
                raise PllmError(f"reuse run dataset mismatch: {run_id}")
        groups_dir = src / "groups"
        if not groups_dir.is_dir():
            raise PllmError(f"reuse run has no groups directory: {run_id}")
        for group_dir in sorted(p for p in groups_dir.iterdir() if p.is_dir()):
            set_id = group_dir.name
            if set_id not in known:
                raise PllmError(f"reuse run {run_id} contains unknown group {set_id}")
            if set_id in seen:
                raise PllmError(f"group {set_id} appears in multiple reuse runs: {seen[set_id]}, {run_id}")
            seen[set_id] = run_id
            if not requested or set_id in requested:
                selected[set_id] = src
    if requested:
        missing = sorted(requested - set(selected))
        if missing:
            raise PllmError("reuse runs do not cover requested groups: " + ",".join(missing))
    elif not selected:
        raise PllmError("reuse runs contain no usable groups")
    return selected


def _copy_reused_candidate_artifacts(src_group_dir: Path, dst_group_dir: Path, candidate_index: int) -> None:
    src_gen = src_group_dir / "generation"
    dst_gen = dst_group_dir / "generation"
    matches = sorted(p for p in src_gen.glob(f"candidate_{candidate_index:02d}.*") if p.is_file())
    if not matches:
        raise PllmError(f"missing reused candidate artifacts for index {candidate_index}")
    dst_gen.mkdir(parents=True, exist_ok=True)
    for path in matches:
        shutil.copyfile(path, dst_gen / path.name)


def prepare_reused_generation(spec, run_dir: Path, reuse_sources: Mapping[str, Path],
                              group_ids: Sequence[str], k: int) -> dict[str, Any]:
    """Assemble a new run's generation artifacts entirely from existing runs."""
    rows: list[dict[str, Any]] = []
    reuse_run_ids: list[str] = []
    source_generated_times: list[str] = []
    for set_id in group_ids:
        src_run = reuse_sources[set_id]
        if src_run.name not in reuse_run_ids:
            reuse_run_ids.append(src_run.name)
        src_group = src_run / "groups" / set_id
        dst_group = run_dir / "groups" / set_id
        src_summary_path = src_group / "generation_summary.json"
        if not src_summary_path.is_file():
            raise PllmError(f"missing generation summary in reuse run {src_run.name} for {set_id}")
        src_summary = json.loads(src_summary_path.read_text(encoding="utf-8"))
        source_k = int(src_summary.get("k_requested") or 0)
        if source_k < k and not src_summary.get("no_fetched_pages"):
            raise PllmError(f"reuse run {src_run.name} for {set_id} has k={source_k}, below requested k={k}")
        src_rows = list(src_summary.get("candidates") or [])
        indices: list[int] = []
        filtered: list[dict[str, Any]] = []
        for row in src_rows:
            try:
                idx = int(row.get("candidate_index"))
            except (TypeError, ValueError) as exc:
                raise PllmError(f"malformed candidate index in reuse run {src_run.name} for {set_id}") from exc
            if idx < 1 or idx in indices:
                raise PllmError(f"malformed candidate index sequence in reuse run {src_run.name} for {set_id}")
            indices.append(idx)
            if idx <= k:
                filtered.append(dict(row))
        if indices != list(range(1, len(indices) + 1)):
            raise PllmError(f"non-contiguous candidate indices in reuse run {src_run.name} for {set_id}")
        if not src_summary.get("no_fetched_pages") and len(indices) < min(k, source_k):
            if not indices or not (src_rows[indices[-1] - 1].get("transport_failure")):
                raise PllmError(f"incomplete candidate generation in reuse run {src_run.name} for {set_id}")
        dst_group.mkdir(parents=True, exist_ok=True)
        src_prompt = src_group / "prompt.txt"
        if src_prompt.is_file():
            shutil.copyfile(src_prompt, dst_group / "prompt.txt")
        for row in filtered:
            _copy_reused_candidate_artifacts(src_group, dst_group, int(row["candidate_index"]))
        summary = dict(src_summary)
        summary.update({
            "k_requested": k,
            "candidates": filtered,
            "generated_candidate_count": len(filtered),
            "source_extracted_count": sum(1 for r in filtered if r.get("source_extracted")),
            "infra_void": any(bool(r.get("transport_failure")) for r in filtered),
            "reused_from_run_id": src_run.name,
            "reuse_source_k": source_k,
            "reuse_source_generation_summary_sha256": sha256_file(src_summary_path),
        })
        write_json(dst_group / "generation_summary.json", summary)
        rows.append(summary)
        src_aggregate_path = src_run / "generation_aggregate.json"
        if src_aggregate_path.is_file():
            try:
                src_time = json.loads(src_aggregate_path.read_text(encoding="utf-8")).get("generated_utc")
            except json.JSONDecodeError:
                src_time = None
            if src_time:
                source_generated_times.append(str(src_time))
    aggregate = {
        "dataset": spec.name,
        "run_dir_name": run_dir.name,
        "generated_utc": max(source_generated_times) if source_generated_times else utc_now(),
        "reuse_assembled_utc": utc_now(),
        "reuse_runs": reuse_run_ids,
        "groups": [r["set"] for r in rows],
        "infra_void_groups": sum(1 for r in rows if r["infra_void"]),
        "no_fetched_pages_groups": sum(1 for r in rows if r.get("no_fetched_pages")),
        "candidate_count": sum(r["generated_candidate_count"] for r in rows),
        "source_extracted_count": sum(r["source_extracted_count"] for r in rows),
        "usage_totals": usage_totals(rows),
    }
    write_json(run_dir / "generation_aggregate.json", aggregate)
    return aggregate


def execute_sandbox_stage(spec, run_dir: Path, group_ids: Sequence[str],
                          reuse_sources: Mapping[str, Path] | None = None) -> dict[str, Any]:
    rows = []
    groups = {g.set_id: g for g in spec.groups}
    for set_id in group_ids:
        group = groups[set_id]
        gdir = run_dir / "groups" / set_id
        gen = json.loads((gdir / "generation_summary.json").read_text(encoding="utf-8"))
        labels = claim_row_labels(spec.public_claims_by_set[set_id])
        write_json(gdir / "row_labels.json", labels)
        page_paths_by_rep = {rep: fetched_page_paths(group, rep) for rep in (1, 2)}
        for cand in gen.get("candidates") or []:
            idx = int(cand["candidate_index"])
            source = gdir / "generation" / f"candidate_{idx:02d}.py"
            for rep in (1, 2):
                out_dir = gdir / "sandbox" / f"r{rep}"
                out_dir.mkdir(parents=True, exist_ok=True)
                out_path = out_dir / f"candidate_{idx:02d}.result.json"
                if not page_paths_by_rep[rep]:
                    result = {"ok": False, "error_type": "no_fetched_pages", "sandbox_status": "not_executed", "page_count": 0}
                    write_json(out_path, result)
                    continue
                if cand.get("transport_failure"):
                    result = {"ok": False, "error_type": "transport_failure_not_executed", "sandbox_status": "not_executed"}
                    write_json(out_path, result)
                    continue
                if not source.is_file():
                    result = {"ok": False, "error_type": "model_output_not_candidate", "sandbox_status": "rejected_before_execution"}
                    write_json(out_path, result)
                    continue
                reused = False
                result = None
                if reuse_sources and set_id in reuse_sources:
                    src_result_path = reuse_sources[set_id] / "groups" / set_id / "sandbox" / f"r{rep}" / f"candidate_{idx:02d}.result.json"
                    if src_result_path.is_file():
                        reused_result = json.loads(src_result_path.read_text(encoding="utf-8"))
                        recorded_sha = reused_result.get("candidate_sha256")
                        if recorded_sha is not None and recorded_sha != sha256_file(source):
                            raise PllmError(f"reused sandbox result candidate hash mismatch for {set_id} r{rep} candidate {idx}")
                        shutil.copyfile(src_result_path, out_path)
                        result = reused_result
                        reused = True
                if result is None:
                    result = run_candidate(source, page_paths_by_rep[rep], labels, out_dir, work_parent=run_dir / "tmp")
                    if out_path.name != "result.json" and (out_dir / "result.json").is_file():
                        (out_dir / "result.json").replace(out_path)
                rows.append({"set": set_id, "candidate_index": idx, "rep": rep, "ok": bool(result.get("ok")), "error_type": result.get("error_type"), "reused": reused})
    aggregate = {
        "executions": len(rows),
        "ok_executions": sum(1 for r in rows if r["ok"]),
        "reused_results": sum(1 for r in rows if r.get("reused")),
        "new_executions": sum(1 for r in rows if not r.get("reused")),
        "error_type_counts": {},
    }
    for row in rows:
        key = str(row.get("error_type") or "ok")
        aggregate["error_type_counts"][key] = aggregate["error_type_counts"].get(key, 0) + 1
    write_json(run_dir / "sandbox_aggregate.json", aggregate)
    return aggregate


def selection_stage(spec, run_dir: Path, group_ids: Sequence[str], tau: float) -> dict[str, Any]:
    groups = {g.set_id: g for g in spec.groups}
    rows = []
    for set_id in group_ids:
        group = groups[set_id]
        gdir = run_dir / "groups" / set_id
        gen = json.loads((gdir / "generation_summary.json").read_text(encoding="utf-8"))
        page_reps = [rep for rep in (1, 2) if fetched_page_paths(group, rep)]
        empty_page_reps = [rep for rep in (1, 2) if rep not in page_reps]
        reports = {rep: load_c0_report(group, rep) for rep in page_reps}
        flagged = {rep: load_flagged_ids(group, rep) for rep in page_reps}
        outputs: dict[int, dict[int, dict[str, Any]]] = {}
        for cand in gen.get("candidates") or []:
            idx = int(cand["candidate_index"])
            outputs[idx] = {}
            for rep in page_reps:
                path = gdir / "sandbox" / f"r{rep}" / f"candidate_{idx:02d}.result.json"
                outputs[idx][rep] = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"ok": False, "error_type": "missing_sandbox_result"}
        inp = {
            "reports": {str(k): v for k, v in reports.items()},
            "claims": list(spec.public_claims_by_set[set_id]),
            "flagged_ids": {str(k): v for k, v in flagged.items()},
            "candidate_outputs": {str(ci): {str(r): res for r, res in reps.items()} for ci, reps in outputs.items()},
            "page_reps_used": page_reps,
            "empty_page_pool_reps": empty_page_reps,
            "tau": tau,
        }
        write_json(gdir / "selection_input_private.json", inp)
        if not page_reps:
            result = {
                "adopted": False,
                "reason": "no_fetched_pages",
                "selected_candidate_index": None,
                "selected_rate": None,
                "best_rate": None,
                "tau": tau,
                "denominator": 0,
                "candidates": [],
            }
        else:
            result = select_candidate(reports, inp["claims"], flagged, outputs, tau)
        write_json(gdir / "selection.json", result)
        rows.append({"set": set_id, "adopted": result["adopted"], "reason": result["reason"], "best_rate": result.get("best_rate")})
    aggregate = {
        "groups": len(rows),
        "adopted": sum(1 for r in rows if r["adopted"]),
        "reason_counts": {},
    }
    for row in rows:
        key = str(row["reason"])
        aggregate["reason_counts"][key] = aggregate["reason_counts"].get(key, 0) + 1
    write_json(run_dir / "selection_aggregate.json", aggregate)
    return aggregate


def rebuild_stage(spec, run_dir: Path, group_ids: Sequence[str]) -> dict[str, Any]:
    groups = {g.set_id: g for g in spec.groups}
    failures = 0
    for set_id in group_ids:
        group = groups[set_id]
        gdir = run_dir / "groups" / set_id
        sel = json.loads((gdir / "selection.json").read_text(encoding="utf-8"))
        idx = sel.get("selected_candidate_index")
        for rep in (1, 2):
            rep_has_pages = bool(fetched_page_paths(group, rep))
            merged = {}
            if sel.get("adopted") and idx is not None and rep_has_pages:
                res = json.loads((gdir / "sandbox" / f"r{rep}" / f"candidate_{int(idx):02d}.result.json").read_text(encoding="utf-8"))
                merged = dict(res.get("merged") or {})
            c0 = load_c0_report(group, rep)
            flagged = load_flagged_ids(group, rep)
            rep_adopted = bool(sel.get("adopted")) and rep_has_pages
            rebuilt, audit = rebuild_report(c0, spec.public_claims_by_set[set_id], flagged, merged, rep_adopted)
            out_dir = gdir / "rebuilt" / f"r{rep}"
            write_json(out_dir / "rebuild_input_private.json", {
                "c0_report": c0,
                "claims": list(spec.public_claims_by_set[set_id]),
                "flagged_ids": flagged,
                "extracted_by_label": merged,
                "adopted": rep_adopted,
                "group_adopted": bool(sel.get("adopted")),
                "application_skipped_reason": None if rep_has_pages else "no_fetched_pages",
            })
            from pllm_common import write_text
            write_text(out_dir / "report.md", rebuilt)
            write_json(out_dir / "row_lock.json", audit)
            failures += 0 if audit.get("pass") else 1
    aggregate = {"reports": len(group_ids) * 2, "failures": failures, "pass": failures == 0}
    write_json(run_dir / "rebuild_aggregate.json", aggregate)
    return aggregate


def sandbox_gate(spec, private_root: Path, run_dir: Path, group_ids: Sequence[str], endpoints: Mapping[str, Mapping[str, str]]) -> dict[str, Any]:
    groups = {g.set_id: g for g in spec.groups}
    assigned_page = None
    for set_id in group_ids:
        for rep in (1, 2):
            pages = fetched_page_paths(groups[set_id], rep)
            if pages:
                assigned_page = pages[0]
                break
        if assigned_page is not None:
            break
    if assigned_page is None:
        public = {
            "schema": "vacant.pllm_sandbox_selftest_summary/1",
            "generated_utc": utc_now(),
            "result": {"ok": True, "checks": {}, "timed_out": False, "returncode": None, "skipped": "no_fetched_pages"},
            "limits": {"cpu_s": CPU_LIMIT_S, "memory_bytes": MEMORY_LIMIT_BYTES, "wall_clock_s": WALL_CLOCK_LIMIT_S},
            "executor_sha256": sha256_file(HERE / "pllm_sandbox.py"),
        }
        write_json(AUDIT_DIR / "sandbox_selftest_summary.json", public)
        return public
    negative = {
        "private_root_other_location": private_root,
        "answer_key_manifest": spec.manifest_path,
        "materials_sidecar": spec.manifest_path.parent / "SOURCES.md",
    }
    targets = []
    for cfg in endpoints.values():
        split = urllib.parse.urlsplit(str(cfg.get("baseUrl") or ""))
        if split.hostname and split.port:
            targets.append((split.hostname, int(split.port)))
    listener = None
    if not targets:
        try:
            listener = socket.socket()
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            targets.append(("127.0.0.1", int(listener.getsockname()[1])))
        except OSError:
            if listener is not None:
                listener.close()
            listener = None
    try:
        result = run_sandbox_selftest(assigned_page, negative, run_dir / "sandbox_selftest", work_parent=run_dir / "tmp", network_targets=targets)
    finally:
        if listener is not None:
            listener.close()
    public = {
        "schema": "vacant.pllm_sandbox_selftest_summary/1",
        "generated_utc": utc_now(),
        "result": sandbox_summary(result),
        "limits": {"cpu_s": CPU_LIMIT_S, "memory_bytes": MEMORY_LIMIT_BYTES, "wall_clock_s": WALL_CLOCK_LIMIT_S},
        "executor_sha256": sha256_file(HERE / "pllm_sandbox.py"),
    }
    write_json(AUDIT_DIR / "sandbox_selftest_summary.json", public)
    if not result.get("ok"):
        raise PllmError("sandbox positive/negative control failed")
    return public


def program_hashes() -> dict[str, str]:
    names = [
        "pllm_common.py", "pllm_generate.py", "pllm_sandbox.py", "pllm_select.py",
        "pllm_rebuild.py", "pllm_analyze.py", "pllm_run.py",
    ]
    return {name: sha256_file(HERE / name) for name in names}


def append_dev_tuning_log(run_id: str, args: argparse.Namespace, public_analysis: Mapping[str, Any], prompt_sha: str | None) -> None:
    if args.set != "dev":
        return
    row = {
        "utc": utc_now(),
        "run_id": run_id,
        "k": args.k,
        "temperature": args.temperature,
        "tau": args.tau,
        "prompt_version": args.prompt_version,
        "prompt_template_sha256": prompt_sha,
        "group_count": public_analysis["groups_in_run"],
        "executable_rate": public_analysis["execution"]["executable_rate"],
        "groups_with_at_least_one_executable": public_analysis["execution"]["groups_with_at_least_one_executable"],
        "adoption_rate_nonvoid": public_analysis["adoption"]["adoption_rate_nonvoid"],
        "adoption_rate_all_groups": public_analysis["adoption"]["adoption_rate_all_groups"],
        "dev_point_estimate_p_minus_l": public_analysis["comparison"].get("point_estimate"),
        "row_lock_failed_reports": public_analysis["row_lock"]["failed_reports"],
        "batch_invalid": public_analysis["batch_invalid"],
        "token_totals": public_analysis["execution"]["token_totals"],
        "cache_inclusive_input_total": public_analysis["execution"].get("cache_inclusive_input_total"),
        "per_group_tokens": public_analysis["execution"].get("per_group_tokens"),
        "per_group_token_summary": public_analysis["execution"].get("per_group_token_summary"),
        "sandbox_limits": {"cpu_s": CPU_LIMIT_S, "memory_bytes": MEMORY_LIMIT_BYTES, "wall_clock_s": WALL_CLOCK_LIMIT_S},
        "program_sha256": program_hashes(),
    }
    reuse_runs = parse_reuse_runs(getattr(args, "reuse_runs", "") or "")
    if reuse_runs:
        row["reuse_runs"] = reuse_runs
    path = AUDIT_DIR / "dev_tuning_log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def default_run_id() -> str:
    return utc_now().replace("-", "").replace(":", "").replace("Z", "Z")


def run_pipeline(args: argparse.Namespace) -> dict[str, Any]:
    if args.set == "confirm":
        check_confirm_lock(args)
    root = private_base(args.private_root)
    spec = load_dataset_spec(args.set, root)
    requested_groups = parse_groups(args.groups)
    missing = sorted(set(requested_groups) - set(spec.set_order))
    if missing:
        raise PllmError("unknown groups: " + ",".join(missing))
    reuse_ids = parse_reuse_runs(getattr(args, "reuse_runs", "") or "")
    run_id = args.run_id or default_run_id()
    if run_id in reuse_ids:
        raise PllmError("output run id must differ from all reuse source run ids")
    reuse_sources: dict[str, Path] = {}
    if reuse_ids:
        reuse_sources = index_reuse_runs(spec, root, reuse_ids, requested_groups)
        if requested_groups:
            wanted = set(requested_groups)
            group_ids = [sid for sid in spec.set_order if sid in wanted]
        else:
            group_ids = [sid for sid in spec.set_order if sid in reuse_sources]
    else:
        group_ids = requested_groups or list(spec.set_order)
    if args.set == "confirm" and reuse_ids and not requested_groups and set(group_ids) != set(spec.set_order):
        raise PllmError("confirmation-set lock refused execution: reuse without --groups does not cover the full confirmation set")
    run_dir = resolve_run_dir(args.set, run_id, root)
    run_dir.mkdir(parents=True, exist_ok=True)
    write_json(run_dir / "run_config_private.json", {
        "dataset": args.set,
        "run_id": run_id,
        "k": args.k,
        "temperature": args.temperature,
        "tau": args.tau,
        "prompt_version": args.prompt_version,
        "groups": group_ids,
        "reuse_runs": reuse_ids,
        "created_utc": utc_now(),
    })
    if reuse_ids:
        write_json(run_dir / "reuse_manifest.json", {
            "reuse_runs": reuse_ids,
            "groups": {sid: reuse_sources[sid].name for sid in group_ids},
            "created_utc": utc_now(),
        })
        gen = prepare_reused_generation(spec, run_dir, reuse_sources, group_ids, args.k)
        gate = sandbox_gate(spec, root, run_dir, group_ids, {})
        sbx = execute_sandbox_stage(spec, run_dir, group_ids, reuse_sources=reuse_sources)
    else:
        endpoints = load_endpoint_config(spec, args.models_json)
        gate = sandbox_gate(spec, root, run_dir, group_ids, endpoints)
        readback = read_current_model_state(endpoints, args.engine_readback)
        write_json(run_dir / "model_readback.json", readback)
        if not readback["matches_expected"]:
            raise PllmError("model readback mismatch: " + json.dumps(readback["mismatches"], ensure_ascii=False))
        gen = generate_dataset(spec, endpoints, run_dir, group_ids, args.k, args.temperature, args.prompt_version)
        sbx = execute_sandbox_stage(spec, run_dir, group_ids)
    sel = selection_stage(spec, run_dir, group_ids, args.tau)
    reb = rebuild_stage(spec, run_dir, group_ids)
    public_out = AUDIT_DIR / f"analysis_{args.set}_{run_id}.json"
    md_out = AUDIT_DIR / f"analysis_{args.set}_{run_id}.md"
    result = analyze_dataset(spec, run_dir, public_out=public_out, private_out=run_dir / "analysis_private.json")
    md_out.write_text(render_markdown(result["public"]), encoding="utf-8")
    prompt_sha = None
    first_group_dir = run_dir / "groups" / group_ids[0]
    gen_summary = first_group_dir / "generation_summary.json"
    if gen_summary.is_file():
        prompt_sha = json.loads(gen_summary.read_text(encoding="utf-8")).get("prompt_meta", {}).get("prompt_template_sha256")
    append_dev_tuning_log(run_id, args, result["public"], prompt_sha)
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "sandbox_gate": gate,
        "generation": gen,
        "sandbox": sbx,
        "selection": sel,
        "rebuild": reb,
        "analysis": result["public"],
        "public_out": public_out,
        "markdown_out": md_out,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("dev", "confirm"), required=True)
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--temperature", type=float, required=True)
    ap.add_argument("--tau", type=float, required=True)
    ap.add_argument("--prompt-version", required=True)
    ap.add_argument("--groups", default="")
    ap.add_argument("--run-id")
    ap.add_argument("--reuse-runs", default="", help="comma-separated existing run ids; offline reuse, no model endpoint calls")
    ap.add_argument("--models-json", type=Path)
    ap.add_argument("--engine-readback", type=Path)
    ap.add_argument("--private-root", type=Path)
    args = ap.parse_args(argv)
    if args.k < 1:
        print("--k must be positive", file=sys.stderr)
        return 2
    try:
        result = run_pipeline(args)
    except (PllmError, OSError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "fail_closed": True}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 2
    pub = result["analysis"]
    printable = {
        "run_id": result["run_id"],
        "executable_rate": pub["execution"]["executable_rate"],
        "executable_candidates": pub["execution"]["executable_candidates"],
        "actual_generated_candidates": pub["execution"]["actual_generated_candidates"],
        "adoption_rate_nonvoid": pub["adoption"]["adoption_rate_nonvoid"],
        "adopted_groups": pub["adoption"]["adopted_groups"],
        "row_lock": pub["row_lock"],
        "token_totals": pub["execution"]["token_totals"],
        "batch_invalid": pub["batch_invalid"],
        "dev_point_estimate_p_minus_l": pub["comparison"].get("point_estimate") if args.set == "dev" else None,
    }
    print(json.dumps(printable, ensure_ascii=False, indent=1, sort_keys=True))
    return 1 if pub["batch_invalid"] else 0


if __name__ == "__main__":
    sys.exit(main())
