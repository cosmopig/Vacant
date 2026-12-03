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
        # Greedy whole-deliverable (first call), not clause-gated ship rate
        k = sum(1 for r in rows if r.get("draft_oracle_success") or r.get("oracle_whole_success"))
        rate = k / n if n else 0
        rec = {"avg_lines": avg_lines, "n": n, "oracle_rate": rate, "in_window": WINDOW[0] <= rate <= WINDOW[1]}
        print(json.dumps(rec))
        (root / "data" / "CALIBRATION_DEV.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
        if rec["in_window"]:
            return
    # Best-effort: keep avg_lines=3 bank already generated; document miss
    (root / "data" / "CALIBRATION_DEV.json").write_text(
        json.dumps({"avg_lines": 3, "note": "no avg_lines hit 20-65% window; proceed avg_lines=3", "in_window": False}, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()