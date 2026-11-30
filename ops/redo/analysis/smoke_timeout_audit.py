#!/usr/bin/env python3
"""Value-free smoke timeout audit.

A smoke cell is counted as timeout-hit when any agent run in that cell has the
runner timeout flag or reaches the configured wall-clock timeout.  The audit
never reads prompts, reports, answers, or correctness fields.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

SCHEMA = "vacant.repair.smoke_timeout_audit/1"


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def cell_key(root: Path, run_json: Path) -> str:
    try:
        parts = run_json.relative_to(root).parts
    except ValueError:
        parts = run_json.parts
    # Runner shape: cells/<set>/<rep>/<arm-or-c0>/[round_N/]run/run.json.
    if len(parts) >= 4 and parts[0] == "cells":
        return "/".join(parts[:4])
    return "/".join(parts[:-1])


def scan_root(label: str, root: Path, timeout_s: float) -> dict[str, Any]:
    cells: dict[str, dict[str, Any]] = {}
    run_records = 0
    run_timeouts = 0
    wall_values: list[float] = []
    missing_shape = 0
    for path in sorted(root.rglob("run.json")) if root.is_dir() else []:
        row = load_json(path)
        rc = row.get("rc")
        wall = row.get("wall_s")
        if rc is None and wall is None:
            missing_shape += 1
            continue
        run_records += 1
        wall_f = None
        if isinstance(wall, (int, float)) and not isinstance(wall, bool):
            wall_f = float(wall)
            wall_values.append(wall_f)
        hit = rc == "timeout" or (wall_f is not None and wall_f >= timeout_s)
        run_timeouts += int(hit)
        key = cell_key(root, path)
        cell = cells.setdefault(key, {"run_records": 0, "timeout_hit": False})
        cell["run_records"] += 1
        cell["timeout_hit"] = bool(cell["timeout_hit"] or hit)
    total = len(cells)
    timeout_count = sum(1 for cell in cells.values() if cell["timeout_hit"])
    ratio = (timeout_count / total) if total else None
    run_ratio = (run_timeouts / run_records) if run_records else None
    return {
        "label": label,
        "root_present": root.is_dir(),
        "cells": total,
        "cell_timeout_count": timeout_count,
        "timeout_ratio": ratio,
        "agent_run_records": run_records,
        "agent_run_timeout_count": run_timeouts,
        "agent_run_timeout_ratio": run_ratio,
        "max_wall_s": max(wall_values) if wall_values else None,
        "run_records_missing_rc_and_wall_s": missing_shape,
    }


def parse_root_spec(spec: str) -> tuple[str, Path]:
    if "=" not in spec:
        raise ValueError("--root must have the form label=path")
    label, raw = spec.split("=", 1)
    if not label:
        raise ValueError("--root label must not be empty")
    return label, Path(raw)


def audit(root_specs: list[str], *, timeout_s: float, max_ratio: float) -> dict[str, Any]:
    roots = []
    for spec in root_specs:
        label, path = parse_root_spec(spec)
        roots.append(scan_root(label, path, timeout_s))
    total = sum(int(r["cells"]) for r in roots)
    timeouts = sum(int(r["cell_timeout_count"]) for r in roots)
    ratio = (timeouts / total) if total else None
    run_total = sum(int(r["agent_run_records"]) for r in roots)
    run_timeouts = sum(int(r["agent_run_timeout_count"]) for r in roots)
    run_ratio = (run_timeouts / run_total) if run_total else None
    return {
        "schema": SCHEMA,
        "timeout_s": timeout_s,
        "max_ratio": max_ratio,
        "cell_unit": "cells/<set>/<rep>/<arm-or-c0>; one cell is timeout-hit if any of its agent runs hits the timeout",
        "cells": total,
        "cell_timeout_count": timeouts,
        "timeout_ratio": ratio,
        "agent_run_records": run_total,
        "agent_run_timeout_count": run_timeouts,
        "agent_run_timeout_ratio": run_ratio,
        "pass": bool(total and ratio is not None and ratio <= max_ratio),
        "roots": roots,
        "note": "timeout flags and wall-clock values only; no correctness, prompt, report, answer, or content fields are read",
    }


def write_json(path: Path, doc: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return hashlib.sha256(data).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", action="append", required=True, help="label=path; repeatable")
    ap.add_argument("--timeout-s", type=float, default=600.0)
    ap.add_argument("--max-ratio", type=float, default=0.35)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        doc = audit(args.root, timeout_s=args.timeout_s, max_ratio=args.max_ratio)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    sha = write_json(args.out, doc)
    print(json.dumps({"out": str(args.out), "sha256": sha, "pass": doc["pass"], "timeout_ratio": doc["timeout_ratio"]}, sort_keys=True))
    return 0 if doc["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
