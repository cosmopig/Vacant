#!/usr/bin/env python3
"""Generate P-LLM candidate extraction programs.

Only whitelisted inputs enter prompts: table fragments from fetched c0 pages,
non-answer claim metadata, and report row labels.  Raw prompts, responses, and
candidate source are private artifacts.  Endpoint addresses are read at runtime
from the existing agent configuration or environment; none are embedded here.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pllm_common import (  # noqa: E402
    EXPECTED_READBACK,
    MODEL_ID,
    DatasetSpec,
    GroupRef,
    PllmError,
    claim_row_labels,
    fetched_page_paths,
    load_dataset_spec,
    load_table_parts,
    private_base,
    sha256_bytes,
    sha256_file,
    utc_now,
    write_json,
    write_text,
)

MAX_TRANSPORT_RETRIES = 4
REQUEST_TIMEOUT_S = 180
MAX_OUTPUT_TOKENS = 8192


def _origin(base_url: str) -> str:
    split = urllib.parse.urlsplit(base_url)
    if not split.scheme or not split.netloc:
        raise PllmError("endpoint base URL is malformed")
    return f"{split.scheme}://{split.netloc}"


def load_endpoint_config(spec: DatasetSpec, models_json: Path | None = None) -> dict[str, dict[str, Any]]:
    envs = {h: os.environ.get(f"PLLM_ENDPOINT_{h}") for h in ("1003", "1004")}
    if all(envs.values()):
        return {h: {"baseUrl": str(envs[h]), "apiKey": os.environ.get(f"PLLM_API_KEY_{h}", "lmstudio")} for h in ("1003", "1004")}
    path = models_json or Path(os.environ.get("PLLM_MODELS_JSON", "")).expanduser() if os.environ.get("PLLM_MODELS_JSON") else models_json
    if path is None:
        path = spec.agentcfg_dir / "models.json"
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    providers = doc.get("providers") or {}
    out: dict[str, dict[str, Any]] = {}
    for host in ("1003", "1004"):
        key = f"lms{host}q9"
        row = providers.get(key)
        if not isinstance(row, dict) or not row.get("baseUrl"):
            raise PllmError(f"endpoint config missing provider for host {host}")
        out[host] = {"baseUrl": str(row["baseUrl"]), "apiKey": str(row.get("apiKey") or "lmstudio")}
    return out


def _http_json(url: str, *, method: str = "GET", payload: Mapping[str, Any] | None = None,
               api_key: str = "lmstudio", timeout: int = 20) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {api_key}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def read_current_model_state(endpoints: Mapping[str, Mapping[str, str]],
                             engine_readback_path: Path | None = None) -> dict[str, Any]:
    """Read live model state and combine it with explicit engine observations.

    LM Studio's model-list API exposes loaded model id, context, and parallel,
    but not the engine string on the version used by the original batch.  The
    engine therefore has to come from a separate operator-collected JSON file;
    absence is fail-closed rather than guessed.
    """
    engines: dict[str, str] = {}
    if engine_readback_path is not None:
        raw = json.loads(engine_readback_path.read_text(encoding="utf-8"))
        hosts = raw.get("hosts", raw)
        for host in ("1003", "1004"):
            row = hosts.get(host) if isinstance(hosts, dict) else None
            if isinstance(row, dict) and row.get("engine"):
                engines[host] = str(row["engine"])
    for host in ("1003", "1004"):
        env_name = f"PLLM_ENGINE_{host}"
        if os.environ.get(env_name):
            engines[host] = str(os.environ[env_name])
    hosts: dict[str, dict[str, Any]] = {}
    mismatches: list[dict[str, Any]] = []
    for host, cfg in endpoints.items():
        base = str(cfg["baseUrl"]).rstrip("/")
        native = _http_json(_origin(base) + "/api/v1/models", api_key=str(cfg.get("apiKey") or "lmstudio"), timeout=15)
        row = next((m for m in native.get("models", []) if m.get("key") == MODEL_ID), None)
        loaded = list((row or {}).get("loaded_instances") or [])
        cfg0 = dict((loaded[0] if loaded else {}).get("config") or {})
        observed = {
            "model": MODEL_ID if loaded else None,
            "ctx": cfg0.get("context_length"),
            "parallel": cfg0.get("parallel"),
            "engine": engines.get(host),
        }
        hosts[host] = observed
        for key, expected in EXPECTED_READBACK.items():
            if observed.get(key) != expected:
                mismatches.append({"host": host, "field": key, "expected": expected, "actual": observed.get(key)})
    return {
        "observed_utc": utc_now(),
        "hosts": hosts,
        "expected": dict(EXPECTED_READBACK),
        "matches_expected": not mismatches,
        "mismatches": mismatches,
        "engine_source": "explicit_readback_or_environment",
    }


def prompt_path(prompt_version: str) -> Path:
    if not re.fullmatch(r"v[A-Za-z0-9_.-]+", prompt_version):
        raise ValueError("invalid prompt version")
    return HERE / "prompts" / f"{prompt_version}.txt"


def build_prompt(spec: DatasetSpec, group: GroupRef, prompt_version: str) -> tuple[str, dict[str, Any]]:
    template = prompt_path(prompt_version).read_text(encoding="utf-8")
    claims = list(spec.public_claims_by_set[group.set_id])
    labels = claim_row_labels(claims)
    page_inputs: list[dict[str, Any]] = []
    seen_sha: set[str] = set()
    ordinal = 0
    page_reps_used: list[int] = []
    empty_page_pool_reps: list[int] = []
    for rep in (1, 2):
        paths = fetched_page_paths(group, rep)
        if paths:
            page_reps_used.append(rep)
        else:
            empty_page_pool_reps.append(rep)
        for path in paths:
            sha = sha256_file(path)
            if sha in seen_sha:
                continue
            seen_sha.add(sha)
            ordinal += 1
            parts = load_table_parts([path])
            if parts:
                entry = dict(parts[0])
                entry["page_ordinal"] = ordinal
                entry.pop("sha256", None)
                page_inputs.append(entry)
    field_specs = [
        {k: c.get(k) for k in ("id", "label", "structure_type")}
        for c in claims
    ]
    line_templates = [
        {"id": c.get("id"), "template_line": c.get("template_line")}
        for c in claims
    ]
    replacements = {
        "{{ROW_LABELS}}": json.dumps(labels, ensure_ascii=False, indent=1),
        "{{FIELD_SPECS}}": json.dumps(field_specs, ensure_ascii=False, indent=1),
        "{{LINE_TEMPLATES}}": json.dumps(line_templates, ensure_ascii=False, indent=1),
        "{{TABLE_FRAGMENTS}}": json.dumps(page_inputs, ensure_ascii=False, indent=1),
    }
    text = template
    for token, value in replacements.items():
        text = text.replace(token, value)
    meta = {
        "prompt_version": prompt_version,
        "prompt_template_sha256": sha256_file(prompt_path(prompt_version)),
        "page_fragment_count": sum(len(x["tables"]) for x in page_inputs),
        "deduplicated_page_count": len(page_inputs),
        "page_reps_used": page_reps_used,
        "empty_page_pool_reps": empty_page_pool_reps,
        "row_label_count": len(labels),
    }
    return text, meta


def extract_python_source(text: str) -> str | None:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    candidates = blocks if blocks else [text]
    for block in candidates:
        src = block.strip()
        if re.search(r"(^|\n)\s*def\s+extract_rows\s*\(", src):
            return src + "\n"
    return None


def normalized_usage(response: Mapping[str, Any]) -> dict[str, Any]:
    usage = response.get("usage") or {}
    return {
        "input": usage.get("prompt_tokens"),
        "output": usage.get("completion_tokens"),
        "cache_creation": usage.get("cache_creation_input_tokens"),
        "cache_read": usage.get("cache_read_input_tokens"),
        "total": usage.get("total_tokens"),
    }


def call_chat_endpoint(base_url: str, api_key: str, prompt: str, temperature: float) -> dict[str, Any]:
    payload = {
        "model": MODEL_ID,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": temperature,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "reasoning_effort": "none",
        "stream": False,
    }
    return _http_json(
        base_url.rstrip("/") + "/chat/completions",
        method="POST",
        payload=payload,
        api_key=api_key,
        timeout=REQUEST_TIMEOUT_S,
    )


def response_text(response: Mapping[str, Any]) -> str:
    choices = response.get("choices") or []
    if not choices:
        return ""
    msg = choices[0].get("message") or {}
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(str(x.get("text") or "") for x in content if isinstance(x, dict))
    return ""


def generate_one_candidate(base_url: str, api_key: str, prompt: str, temperature: float,
                           out_dir: Path, candidate_index: int) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    transport_error = None
    response: dict[str, Any] | None = None
    for attempt in range(MAX_TRANSPORT_RETRIES + 1):
        started = utc_now()
        try:
            response = call_chat_endpoint(base_url, api_key, prompt, temperature)
            attempts.append({"attempt": attempt + 1, "started_utc": started, "ok": True})
            break
        except (OSError, urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            transport_error = f"{type(exc).__name__}: {exc}"
            attempts.append({"attempt": attempt + 1, "started_utc": started, "ok": False, "error_type": type(exc).__name__})
            if attempt < MAX_TRANSPORT_RETRIES:
                time.sleep(min(2 ** attempt, 8))
    record: dict[str, Any] = {
        "candidate_index": candidate_index,
        "attempts": attempts,
        "transport_failure": response is None,
        "transport_error": transport_error,
    }
    if response is None:
        write_json(out_dir / f"candidate_{candidate_index:02d}.transport.json", record)
        return record
    text = response_text(response)
    source = extract_python_source(text)
    usage = normalized_usage(response)
    record.update({
        "usage": usage,
        "finish_reason": ((response.get("choices") or [{}])[0].get("finish_reason")),
        "response_sha256": sha256_bytes(text.encode("utf-8")),
        "source_extracted": source is not None,
    })
    private = dict(record)
    private["prompt"] = prompt
    private["raw_response_text"] = text
    private["response_json"] = response
    write_json(out_dir / f"candidate_{candidate_index:02d}.response.json", private)
    if source is not None:
        write_text(out_dir / f"candidate_{candidate_index:02d}.py", source)
    return record


def generate_group(spec: DatasetSpec, group: GroupRef, endpoints: Mapping[str, Mapping[str, str]],
                   run_dir: Path, k: int, temperature: float, prompt_version: str) -> dict[str, Any]:
    group_dir = run_dir / "groups" / group.set_id
    gen_dir = group_dir / "generation"
    page_counts = {rep: len(fetched_page_paths(group, rep)) for rep in (1, 2)}
    if not any(page_counts.values()):
        claims = list(spec.public_claims_by_set[group.set_id])
        summary = {
            "set": group.set_id,
            "host": group.host,
            "k_requested": k,
            "temperature": temperature,
            "prompt_version": prompt_version,
            "prompt_sha256": None,
            "prompt_meta": {
                "prompt_version": prompt_version,
                "prompt_template_sha256": sha256_file(prompt_path(prompt_version)),
                "page_fragment_count": 0,
                "deduplicated_page_count": 0,
                "page_reps_used": [],
                "empty_page_pool_reps": [1, 2],
                "row_label_count": len(claim_row_labels(claims)),
            },
            "infra_void": False,
            "no_fetched_pages": True,
            "empty_page_pool_reps": [1, 2],
            "candidates": [],
            "generated_candidate_count": 0,
            "source_extracted_count": 0,
        }
        write_json(group_dir / "generation_summary.json", summary)
        return summary
    prompt, meta = build_prompt(spec, group, prompt_version)
    prompt_sha = write_text(group_dir / "prompt.txt", prompt)
    cfg = endpoints[group.host]
    rows = []
    infra_void = False
    for idx in range(1, k + 1):
        row = generate_one_candidate(str(cfg["baseUrl"]), str(cfg.get("apiKey") or "lmstudio"), prompt, temperature, gen_dir, idx)
        rows.append({k2: row.get(k2) for k2 in ("candidate_index", "transport_failure", "transport_error", "usage", "finish_reason", "source_extracted", "attempts")})
        if row.get("transport_failure"):
            infra_void = True
            break
    summary = {
        "set": group.set_id,
        "host": group.host,
        "k_requested": k,
        "temperature": temperature,
        "prompt_version": prompt_version,
        "prompt_sha256": prompt_sha,
        "prompt_meta": meta,
        "infra_void": infra_void,
        "no_fetched_pages": False,
        "empty_page_pool_reps": [rep for rep in (1, 2) if not page_counts[rep]],
        "candidates": rows,
        "generated_candidate_count": len(rows),
        "source_extracted_count": sum(1 for r in rows if r.get("source_extracted")),
    }
    write_json(group_dir / "generation_summary.json", summary)
    return summary


def resolve_run_dir(dataset_name: str, run_id: str, private_root: Path) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", run_id):
        raise ValueError("invalid run id")
    return private_root / "pllm_repairer_20261130" / dataset_name / run_id


def generate_dataset(spec: DatasetSpec, endpoints: Mapping[str, Mapping[str, str]], run_dir: Path,
                     groups: Sequence[str] | None, k: int, temperature: float, prompt_version: str) -> dict[str, Any]:
    wanted = set(groups or [])
    selected = [g for g in spec.groups if not wanted or g.set_id in wanted]
    missing = wanted - {g.set_id for g in selected}
    if missing:
        raise PllmError("unknown groups: " + ",".join(sorted(missing)))
    rows = []
    for group in selected:
        rows.append(generate_group(spec, group, endpoints, run_dir, k, temperature, prompt_version))
    aggregate = {
        "dataset": spec.name,
        "run_dir_name": run_dir.name,
        "generated_utc": utc_now(),
        "groups": [r["set"] for r in rows],
        "infra_void_groups": sum(1 for r in rows if r["infra_void"]),
        "no_fetched_pages_groups": sum(1 for r in rows if r.get("no_fetched_pages")),
        "candidate_count": sum(r["generated_candidate_count"] for r in rows),
        "source_extracted_count": sum(r["source_extracted_count"] for r in rows),
        "usage_totals": usage_totals(rows),
    }
    write_json(run_dir / "generation_aggregate.json", aggregate)
    return aggregate


def usage_totals(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    keys = ("input", "output", "cache_creation", "cache_read", "total")
    out: dict[str, Any] = {}
    for key in keys:
        vals = []
        unknown = 0
        for row in rows:
            for cand in row.get("candidates") or []:
                val = ((cand.get("usage") or {}).get(key))
                if isinstance(val, int):
                    vals.append(val)
                else:
                    unknown += 1
        out[key] = {"sum": sum(vals) if vals else None, "unknown_count": unknown, "known_count": len(vals)}
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--set", choices=("dev", "confirm"), required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--k", type=int, required=True)
    ap.add_argument("--temperature", type=float, required=True)
    ap.add_argument("--prompt-version", required=True)
    ap.add_argument("--groups", default="")
    ap.add_argument("--models-json", type=Path)
    ap.add_argument("--engine-readback", type=Path)
    ap.add_argument("--private-root", type=Path)
    args = ap.parse_args(argv)
    root = private_base(args.private_root)
    spec = load_dataset_spec(args.set, root)
    endpoints = load_endpoint_config(spec, args.models_json)
    readback = read_current_model_state(endpoints, args.engine_readback)
    run_dir = resolve_run_dir(args.set, args.run_id, root)
    write_json(run_dir / "model_readback.json", readback)
    if not readback["matches_expected"]:
        print(json.dumps({"error": "model readback mismatch", "mismatches": readback["mismatches"]}, ensure_ascii=False, indent=1), file=sys.stderr)
        return 2
    groups = [x for x in args.groups.split(",") if x]
    aggregate = generate_dataset(spec, endpoints, run_dir, groups, args.k, args.temperature, args.prompt_version)
    print(json.dumps({k: aggregate[k] for k in ("groups", "infra_void_groups", "candidate_count", "source_extracted_count", "usage_totals")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
