#!/usr/bin/env python3
"""Pick the C-baseline provider jobs value from a vLLM probe and archived turn counts.

The selection rule is deliberately small and fixed:
  * for the per-round latency gate at each probed concurrency, use the largest mean
    latency across the two preregistered context lengths (a conservative upper envelope);
  * for the 600 s inner-attempt ceiling-hit estimate, use the mean latency of the
    p90-context row only (ctx_tokens=21000), then compute
    mean(turn_count * latency_s > 600) over the supplied archived per-attempt turn counts;
  * choose the largest concurrency with gate latency <= 12 s and estimated hit rate <= 0.35.
A concurrency with probe transport errors is not eligible because its latency was not
measured cleanly. If nothing is eligible, selected_jobs is null: do not launch.

Stdlib only. The pure functions are choose_jobs(), choose_common_context(), and
parse_vllm_startup_capacity(); the CLI only parses files and prints.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any

MAX_LATENCY_S = 12.0
CEILING_S = 600.0
MAX_CAP_RATE = 0.35
PROBE_CTX_TOKENS = (5000, 21000)
P90_CTX_TOKENS = 21000
DEFAULT_CANDIDATE_C = 131072
MIN_COMMON_C = 65536

_KV_CACHE_RE = re.compile(r"GPU KV cache size:\s*([0-9][0-9,]*)\s*tokens", re.IGNORECASE)
_MAX_CONCURRENCY_RE = re.compile(
    r"Maximum concurrency for\s+([0-9][0-9,]*)\s+tokens per request:\s*([0-9]+(?:\.[0-9]+)?)x?\b",
    re.IGNORECASE,
)
_MAX_MODEL_LEN_RE = re.compile(
    r"(?:--max-model-len(?:=|\s+)|max_model_len\s*[=:]\s*)([0-9][0-9,]*)\b",
    re.IGNORECASE,
)


def _int_token(text: str) -> int:
    return int(text.replace(",", ""))


def parse_vllm_startup_capacity(text: str) -> dict[str, Any]:
    """Parse the vLLM 0.30.0 startup lines used as memory-capacity evidence.

    The expected shapes are, for example:
      ``--max-model-len 65536`` (or ``max_model_len=65536`` in a config dump)
      ``GPU KV cache size: 123,456 tokens``
      ``Maximum concurrency for 131072 tokens per request: 0.94x``

    vLLM can print wrapped logger prefixes before these sentences; matching is
    line-oriented but not anchored. If a line family appears more than once, the
    last occurrence is the operative value and all occurrences are preserved in
    the ``*_all`` fields for audit.
    """
    kv_all = [_int_token(m.group(1)) for m in _KV_CACHE_RE.finditer(text)]
    conc_all = [
        {"tokens_per_request": _int_token(m.group(1)), "concurrency": float(m.group(2))}
        for m in _MAX_CONCURRENCY_RE.finditer(text)
    ]
    len_all = [_int_token(m.group(1)) for m in _MAX_MODEL_LEN_RE.finditer(text)]
    if not kv_all and not conc_all and not len_all:
        raise ValueError("no vLLM max-model-len, KV-cache, or maximum-concurrency startup lines found")
    out: dict[str, Any] = {
        "max_model_len": len_all[-1] if len_all else None,
        "max_model_len_all": len_all,
        "kv_cache_tokens": kv_all[-1] if kv_all else None,
        "kv_cache_tokens_all": kv_all,
        "maximum_concurrency": conc_all[-1] if conc_all else None,
        "maximum_concurrency_all": conc_all,
    }
    return out


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a positive integer")
    if isinstance(value, int):
        out = value
    elif isinstance(value, str) and value.strip().isdigit():
        out = int(value.strip())
    else:
        raise ValueError(f"{name} must be a positive integer")
    if out <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return out


def choose_common_context(
    kv_capacity_tokens_by_jobs: dict[Any, Any],
    candidate_c: int = DEFAULT_CANDIDATE_C,
    *,
    min_c: int = MIN_COMMON_C,
) -> tuple[int, int] | str:
    """Return ``(C, jobs_27b)`` or ``"STOP"`` under the frozen common-context rule.

    ``kv_capacity_tokens_by_jobs`` maps a candidate 27B jobs level to the total
    KV-cache capacity in tokens reported by vLLM when probed at that level. The
    caller should pass only jobs levels that are otherwise admissible (for
    example, levels not rejected by the latency/ceiling probe). For each level,
    the conservative per-sequence length is ``floor(kv_tokens / jobs)``. Levels
    are tried from high to low; the first level whose per-sequence length reaches
    ``min_c`` wins, with ``C = min(candidate_c, floor(kv_tokens / jobs))``. If
    even jobs=1 cannot reach ``min_c``, return ``"STOP"``.
    """
    candidate = _positive_int(candidate_c, "candidate_c")
    floor_c = _positive_int(min_c, "min_c")
    if candidate < floor_c:
        raise ValueError("candidate_c must be >= min_c")
    if not isinstance(kv_capacity_tokens_by_jobs, dict) or not kv_capacity_tokens_by_jobs:
        raise ValueError("kv_capacity_tokens_by_jobs must be a non-empty mapping")
    capacities: dict[int, int] = {}
    for raw_jobs, raw_capacity in kv_capacity_tokens_by_jobs.items():
        jobs = _positive_int(raw_jobs, "jobs")
        capacity = _positive_int(raw_capacity, "KV capacity tokens")
        if jobs in capacities:
            raise ValueError(f"duplicate jobs level {jobs}")
        capacities[jobs] = capacity

    for jobs in sorted(capacities, reverse=True):
        per_sequence = capacities[jobs] // jobs
        c = min(candidate, per_sequence)
        if c >= floor_c:
            return (c, jobs)
    return "STOP"


def parse_probe_text(text: str) -> list[dict[str, Any]]:
    """Parse either vllm_concurrency_probe.py stdout or a JSON object/list saved from it."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("empty probe input")
    try:
        obj = json.loads(stripped)
    except ValueError:
        obj = None
    if isinstance(obj, dict) and isinstance(obj.get("rows"), list):
        return list(obj["rows"])
    if isinstance(obj, list):
        return list(obj)

    done_rows: list[dict[str, Any]] = []
    line_rows: list[dict[str, Any]] = []
    for line in stripped.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("PROBE_DONE"):
            payload = json.loads(s.split(None, 1)[1])
            if isinstance(payload.get("rows"), list):
                done_rows.extend(payload["rows"])
            continue
        if s.startswith("{"):
            row = json.loads(s)
            if isinstance(row, dict) and "concurrency" in row:
                line_rows.append(row)
    rows = done_rows or line_rows
    if not rows:
        raise ValueError("no probe rows found")
    return rows


def turn_counts_from_obj(obj: Any) -> list[int]:
    if isinstance(obj, dict):
        if isinstance(obj.get("turn_counts"), list):
            obj = obj["turn_counts"]
        elif isinstance(obj.get("counts"), list):
            obj = obj["counts"]
        elif isinstance(obj.get("histogram"), dict):
            expanded: list[int] = []
            for k, v in obj["histogram"].items():
                expanded += [int(k)] * int(v)
            obj = expanded
    if not isinstance(obj, list) or not obj:
        raise ValueError("turn counts must be a non-empty list or an object with turn_counts/counts/histogram")
    out = []
    for x in obj:
        if isinstance(x, bool) or int(x) != x or int(x) <= 0:
            raise ValueError(f"invalid turn count {x!r}")
        out.append(int(x))
    return out


def choose_jobs(
    probe_rows: list[dict[str, Any]],
    turn_counts: list[int],
    *,
    max_latency_s: float = MAX_LATENCY_S,
    ceiling_s: float = CEILING_S,
    max_cap_rate: float = MAX_CAP_RATE,
) -> dict[str, Any]:
    """Pure selection function; raises ValueError on malformed input."""
    if not probe_rows:
        raise ValueError("no probe rows")
    if not turn_counts:
        raise ValueError("no turn counts")
    counts = turn_counts_from_obj(list(turn_counts))
    by_c: dict[int, dict[int, dict[str, Any]]] = {}
    for row in probe_rows:
        c = _positive_int(row.get("concurrency"), "concurrency")
        ctx = _positive_int(row.get("ctx_tokens"), "ctx_tokens")
        if ctx not in PROBE_CTX_TOKENS:
            raise ValueError(f"probe ctx_tokens {ctx} is not one of the preregistered lengths {PROBE_CTX_TOKENS}")
        if row.get("mean_s") is None:
            raise ValueError(f"concurrency {c} ctx {ctx} missing mean_s")
        rows_for_c = by_c.setdefault(c, {})
        if ctx in rows_for_c:
            raise ValueError(f"duplicate probe row for concurrency {c} ctx {ctx}")
        rows_for_c[ctx] = row

    levels = []
    for c in sorted(by_c):
        rows_by_ctx = by_c[c]
        if set(rows_by_ctx) != set(PROBE_CTX_TOKENS):
            raise ValueError(
                f"concurrency {c} must have exactly one row for each preregistered ctx {PROBE_CTX_TOKENS}; "
                f"got {sorted(rows_by_ctx)}"
            )
        rs = list(rows_by_ctx.values())
        # Conservative upper envelope across the preregistered context lengths for the 12 s gate.
        latency_gate = max(float(r["mean_s"]) for r in rs)
        # The ceiling-hit estimate is deliberately tied to the p90-context row only.
        latency_cap_basis = float(rows_by_ctx[P90_CTX_TOKENS]["mean_s"])
        errors = sum(int(r.get("errors") or 0) for r in rs)
        n = sum(int(r.get("n") or 0) for r in rs)
        if any(int(r.get("n") or 0) <= 0 for r in rs):
            raise ValueError(f"concurrency {c} has a context row with no successful probe samples")
        cap_hits = sum(1 for turns in counts if turns * latency_cap_basis > ceiling_s)
        cap_rate = cap_hits / len(counts)
        eligible = errors == 0 and latency_gate <= max_latency_s and cap_rate <= max_cap_rate
        levels.append({
            "jobs": c,
            "latency_gate_basis_s": latency_gate,
            "latency_basis_s": latency_cap_basis,
            "p90_ctx_tokens": P90_CTX_TOKENS,
            "latency_limit_s": max_latency_s,
            "probe_samples": n,
            "probe_errors": errors,
            "cap_hit_n": cap_hits,
            "cap_denominator": len(counts),
            "cap_rate_estimate": cap_rate,
            "cap_rate_limit": max_cap_rate,
            "eligible": eligible,
        })
    ok = [x for x in levels if x["eligible"]]
    chosen = max(ok, key=lambda x: x["jobs"]) if ok else None
    return {
        "selected_jobs": chosen["jobs"] if chosen else None,
        "selected_latency_gate_basis_s": chosen["latency_gate_basis_s"] if chosen else None,
        "selected_latency_basis_s": chosen["latency_basis_s"] if chosen else None,
        "selected_cap_rate_estimate": chosen["cap_rate_estimate"] if chosen else None,
        "rule": {
            "probe_ctx_tokens": list(PROBE_CTX_TOKENS),
            "latency_gate": "largest mean_s across the two preregistered context rows <= 12 s",
            "cap_rate": "share of archived attempts with turn_count * p90-context-row mean_s > 600, must be <= 0.35",
            "p90_ctx_tokens": P90_CTX_TOKENS,
            "errors": "any probe transport error makes that concurrency ineligible",
        },
        "levels": levels,
    }


def load_turn_counts(path: pathlib.Path) -> list[int]:
    return turn_counts_from_obj(json.loads(path.read_text(encoding="utf-8")))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("probe_json", type=pathlib.Path, help="probe stdout or JSON containing rows")
    ap.add_argument("turn_counts_json", type=pathlib.Path, help="JSON list/object of archived per-attempt turn counts")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON")
    a = ap.parse_args(argv)
    rows = parse_probe_text(a.probe_json.read_text(encoding="utf-8"))
    counts = load_turn_counts(a.turn_counts_json)
    out = choose_jobs(rows, counts)
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        if out["selected_jobs"] is None:
            print("selected_jobs=NONE (no probed concurrency satisfies both rules; do not launch)")
        else:
            print(f"selected_jobs={out['selected_jobs']}")
            print(f"selected_latency_gate_basis_s={out['selected_latency_gate_basis_s']:.3f}")
            print(f"selected_latency_basis_s={out['selected_latency_basis_s']:.3f} (p90 context row)")
            print(f"selected_cap_rate_estimate={out['selected_cap_rate_estimate']:.6f}")
        for lv in out["levels"]:
            print(
                "level jobs={jobs}: gate_latency={latency_gate_basis_s:.3f}s "
                "p90_ctx_latency={latency_basis_s:.3f}s cap_rate={cap_rate_estimate:.6f} "
                "errors={probe_errors} eligible={eligible}".format(**lv)
            )
    return 0 if out["selected_jobs"] is not None else 1


if __name__ == "__main__":
    sys.exit(main())
