#!/usr/bin/env python3
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "study2"))
from generate_study2_bank import _render  # noqa: E402
import random


def main() -> None:
    seed, avg_lines = 271, 3
    n_dev, n_hold = 10, 120
    rng = random.Random(seed)
    tasks = []
    for i in range(n_dev):
        t = _render(rng, avg_lines=avg_lines, corrupt=False)
        t["task_id"] = f"s3_dev_{i:03d}"
        tasks.append(t)
    for i in range(n_hold):
        t = _render(rng, avg_lines=avg_lines, corrupt=False)
        t["task_id"] = f"s3_hold_{i:03d}"
        tasks.append(t)
    bank = {
        "seed": seed,
        "avg_lines": avg_lines,
        "tasks": tasks,
        "split": {
            "study3_dev_ids": [t["task_id"] for t in tasks if t["task_id"].startswith("s3_dev_")],
            "study3_holdout_ids": [t["task_id"] for t in tasks if t["task_id"].startswith("s3_hold_")],
        },
    }
    out = Path(__file__).parent / "data" / "tasks_study3.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(bank, indent=2, ensure_ascii=False).encode("utf-8")
    out.write_bytes(raw)
    h = hashlib.sha256(raw).hexdigest()
    (out.parent / "BANK_SHA256.json").write_text(json.dumps({"tasks_study3.json": h, "seed": seed}, indent=2))
    print(h)


if __name__ == "__main__":
    main()