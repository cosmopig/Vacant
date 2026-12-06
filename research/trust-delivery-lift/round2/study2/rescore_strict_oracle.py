#!/usr/bin/env python3
"""0-CPU: re-score saved finals with strict pre-8a20fa5d oracle."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from checks_study2_strict import oracle_whole_strict


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=Path, required=True)
    ap.add_argument("--bank", type=Path, default=Path(__file__).parent / "data" / "tasks_study2.json")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    bank = {t["task_id"]: t for t in json.loads(args.bank.read_text())["tasks"]}
    rows = [json.loads(l) for l in args.rows.read_text().splitlines() if l.strip()]
    out = {"label": "strict_oracle_sensitivity", "per_arm": {}}
    by_arm: dict[str, list] = {}
    for r in rows:
        by_arm.setdefault(r["arm"], []).append(r)
    for arm, rs in sorted(by_arm.items()):
        n = len(rs)
        k_lenient = sum(1 for r in rs if r.get("oracle_whole_success"))
        k_strict = sum(1 for r in rs if oracle_whole_strict(r.get("final") or {}, bank[r["task_id"]]))
        out["per_arm"][arm] = {
            "n": n,
            "lenient_oracle_rate": k_lenient / n if n else 0,
            "strict_oracle_rate": k_strict / n if n else 0,
            "delta_strict_minus_lenient_pp": (k_strict - k_lenient) / n * 100 if n else 0,
        }
    args.out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({"n_rows": len(rows), "arms": list(out["per_arm"].keys())}))


if __name__ == "__main__":
    main()