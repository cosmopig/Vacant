"""Tests for the value-free smoke timeout audit."""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.analysis.smoke_timeout_audit import audit  # noqa: E402


def write_run(root: Path, rel: str, payload: dict) -> None:
    path = root / rel / "run.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_timeout_ratio_counts_cells_not_individual_round_runs(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_run(root, "cells/set_01/r1/c0/run", {"rc": 0, "wall_s": 10.0, "verdict": "correct"})
    write_run(root, "cells/set_01/r1/L/round_1/run", {"rc": "timeout", "wall_s": 600.2})
    write_run(root, "cells/set_01/r1/L/round_2/run", {"rc": 0, "wall_s": 20.0})
    write_run(root, "cells/set_01/r2/c0/run", {"rc": 0, "wall_s": 601.0})
    write_run(root, "cells/set_01/r2/R/round_1/run", {"rc": 0, "wall_s": 20.0})
    doc = audit([f"h={root}"], timeout_s=600.0, max_ratio=0.35)
    assert doc["cells"] == 4
    assert doc["cell_timeout_count"] == 2
    assert doc["timeout_ratio"] == 0.5
    assert doc["agent_run_records"] == 5
    assert doc["agent_run_timeout_count"] == 2
    assert doc["agent_run_timeout_ratio"] == 0.4
    assert doc["pass"] is False
    assert doc["roots"][0]["max_wall_s"] == 601.0


def test_timeout_ratio_passes_at_or_below_threshold(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for i in range(20):
        write_run(root, f"cells/set_01/r1/a{i}/run", {"rc": "timeout" if i < 7 else 0, "wall_s": 10.0})
    doc = audit([f"h={root}"], timeout_s=600.0, max_ratio=0.35)
    assert doc["cell_timeout_count"] == 7
    assert doc["timeout_ratio"] == 0.35
    assert doc["pass"] is True


def test_records_without_rc_and_wall_are_not_denominator(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_run(root, "cells/set_01/r1/c0/run", {})
    write_run(root, "cells/set_01/r1/L/round_1/run", {"rc": 0, "wall_s": 1.0})
    doc = audit([f"h={root}"], timeout_s=600.0, max_ratio=0.35)
    assert doc["cells"] == 1
    assert doc["agent_run_records"] == 1
    assert doc["roots"][0]["run_records_missing_rc_and_wall_s"] == 1
    assert doc["pass"] is True
