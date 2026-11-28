#!/usr/bin/env python3
"""Dev-only: greedy ONE oracle rate must land in 20–65%."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

WINDOW = (0.20, 0.65)


def main() -> None:
    root = Path(__file__).parent
    for avg_lines in (2, 3, 4):
        subprocess.check_call(
            [sys.executable, str(root / "generate_study2_bank.py"), "--avg-lines", str(avg_lines)],
            cwd=root,
        )
        out = root / "data" / "calibration_dev"
        py = Path("/agent/repos/Vacant/.venv/bin/python")
        subprocess.check_call(
            [str(py), str(root / "harness_study2.py"), "--split", "dev_ids", "--arms", "ONE", "--out", str(out)],
            cwd=str(root),
        )
        rows = [json.loads(l) for l in (out / "rows.jsonl").read_text().splitlines() if l.strip()]
        n = len(rows)
        k = sum(1 for r in rows if r.get("oracle_whole_success"))
        rate = k / n if n else 0
        rec = {"avg_lines": avg_lines, "n": n, "oracle_rate": rate, "in_window": WINDOW[0] <= rate <= WINDOW[1]}
        print(json.dumps(rec))
        (root / "data" / "CALIBRATION_DEV.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
        if rec["in_window"]:
            return
    raise SystemExit("no avg_lines in 20-65% window")


if __name__ == "__main__":
    main()