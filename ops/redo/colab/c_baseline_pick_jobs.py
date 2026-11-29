#!/usr/bin/env python3
"""Pick the C-baseline provider jobs value from a vLLM probe and archived turn counts.

The selection rule is deliberately small and fixed:
  * for each probed concurrency, use the largest mean per-round latency across the
    probed context lengths (a conservative upper envelope);
  * estimate the 600 s inner-attempt ceiling-hit rate as
    mean(turn_count * latency_s > 600) over the supplied archived per-attempt turn counts;
  * choose the largest concurrency with latency <= 12 s and estimated hit rate <= 0.35.
A concurrency with probe transport errors is not eligible because its latency was not
measured cleanly. If nothing is eligible, selected_jobs is null: do not launch.

Stdlib only. The pure function is choose_jobs(); the CLI only parses files and prints.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any

MAX_LATENCY_S = 12.0
CEILING_S = 600.0
MAX_CAP_RATE = 0.35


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
    by_c: dict[int, list[dict[str, Any]]] = {}
    for row in probe_rows:
        c = int(row["concurrency"])
        if c <= 0:
            raise ValueError(f"invalid concurrency {c}")
        if row.get("mean_s") is None:
            raise ValueError(f"concurrency {c} missing mean_s")
        by_c.setdefault(c, []).append(row)

    levels = []
    for c in sorted(by_c):
        rs = by_c[c]
        # Conservative upper envelope across the preregistered context lengths.
        latency = max(float(r["mean_s"]) for r in rs)
        errors = sum(int(r.get("errors") or 0) for r in rs)
        n = sum(int(r.get("n") or 0) for r in rs)
        if n <= 0:
            raise ValueError(f"concurrency {c} has no successful probe samples")
        cap_hits = sum(1 for turns in counts if turns * latency > ceiling_s)
        cap_rate = cap_hits / len(counts)
        eligible = errors == 0 and latency <= max_latency_s and cap_rate <= max_cap_rate
        levels.append({
            "jobs": c,
            "latency_basis_s": latency,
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
        "selected_latency_basis_s": chosen["latency_basis_s"] if chosen else None,
        "selected_cap_rate_estimate": chosen["cap_rate_estimate"] if chosen else None,
        "rule": {
            "latency": "largest mean_s across probed context lengths <= 12 s",
            "cap_rate": "share of archived attempts with turn_count * latency_basis_s > 600, must be <= 0.35",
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
            print(f"selected_latency_basis_s={out['selected_latency_basis_s']:.3f}")
            print(f"selected_cap_rate_estimate={out['selected_cap_rate_estimate']:.6f}")
        for lv in out["levels"]:
            print(
                "level jobs={jobs}: latency={latency_basis_s:.3f}s cap_rate={cap_rate_estimate:.6f} "
                "errors={probe_errors} eligible={eligible}".format(**lv)
            )
    return 0 if out["selected_jobs"] is not None else 1


if __name__ == "__main__":
    sys.exit(main())
