#!/usr/bin/env python3
"""Small offline self-test for c_baseline_pick_jobs.py (stdlib only)."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import c_baseline_pick_jobs as pick  # noqa: E402


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def main() -> int:
    rows = [
        {"ctx_tokens": 1000, "concurrency": 1, "n": 2, "errors": 0, "mean_s": 8.0},
        {"ctx_tokens": 4000, "concurrency": 1, "n": 2, "errors": 0, "mean_s": 9.0},
        {"ctx_tokens": 1000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 10.0},
        {"ctx_tokens": 4000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 15.0},
        {"ctx_tokens": 1000, "concurrency": 3, "n": 2, "errors": 0, "mean_s": 11.0},
        {"ctx_tokens": 4000, "concurrency": 3, "n": 2, "errors": 0, "mean_s": 11.5},
    ]
    counts = [5, 10, 20, 30]
    out = pick.choose_jobs(rows, counts)
    # c=3: worst latency 11.5; only turn_count 30 exceeds 600 (345? no: 30*11.5=345,
    # so all four pass). It is the maximum eligible level.
    check(out["selected_jobs"] == 3, f"expected jobs 3, got {out['selected_jobs']}")
    check(abs(out["selected_latency_basis_s"] - 11.5) < 1e-9, "latency basis must use worst context row")
    check(out["selected_cap_rate_estimate"] == 0.0, "cap rate should be zero in fixture")

    # At c=2 with latency 15, the 40-turn attempt hits 600 (40*15=600 does NOT hit;
    # strict > means 41 does).
    rows2 = [dict(r, concurrency=2) for r in rows[:2]] + [dict(r, concurrency=4) for r in rows[2:4]]
    out2 = pick.choose_jobs(rows2, [10, 40, 41])
    lv4 = next(x for x in out2["levels"] if x["jobs"] == 4)
    check(lv4["cap_hit_n"] == 1 and abs(lv4["cap_rate_estimate"] - 1 / 3) < 1e-9, "strict > 600 cap accounting")

    # Errors make a level ineligible; if the only remaining level is slower than 12 s,
    # the launcher must fail closed with selected_jobs=None.
    bad = [
        {"ctx_tokens": 4000, "concurrency": 1, "n": 1, "errors": 0, "mean_s": 13.0},
        {"ctx_tokens": 4000, "concurrency": 2, "n": 1, "errors": 1, "mean_s": 8.0},
    ]
    out3 = pick.choose_jobs(bad, [1])
    check(out3["selected_jobs"] is None, "error/slow levels must fail closed")

    text = '{"ctx_tokens":4000,"concurrency":2,"n":1,"errors":0,"mean_s":8.0}\n' \
        + 'PROBE_DONE {"model":"m","rows":[{"ctx_tokens":4000,"concurrency":4,"n":1,"errors":0,"mean_s":7.0}]}\n'
    parsed = pick.parse_probe_text(text)
    check(parsed[0]["concurrency"] == 4, "PROBE_DONE rows take precedence over row echoes")
    check(pick.turn_counts_from_obj({"histogram": {"5": 2, "7": 1}}) == [5, 5, 7], "histogram expansion")

    # Common-context rule: try higher jobs first, but never below the 65536 floor.
    check(
        pick.choose_common_context({1: 262144, 2: 200000}) == (100000, 2),
        "common C uses floor(KV tokens / jobs) at the highest feasible jobs level",
    )
    check(
        pick.choose_common_context({1: 262144, 2: 100000, 3: 196608}) == (65536, 3),
        "common C lower bound 65536 is feasible and exact at jobs=3",
    )
    check(
        pick.choose_common_context({1: 70000, 2: 130000}) == (70000, 1),
        "jobs must be reduced to 1 when jobs=2 cannot reach the 65536 floor",
    )
    check(
        pick.choose_common_context({1: 65535, 2: 131070}) == "STOP",
        "STOP when even jobs=1 cannot reach the 65536 floor",
    )
    check(
        pick.choose_common_context({"2": "262144"}, candidate_c=131072) == (131072, 2),
        "string integer jobs/capacities are accepted and candidate C caps the result",
    )

    capacity_text = (
        "Starting vLLM: vllm serve model --max-model-len 65536 --max-num-seqs 2\n"
        "INFO 11-29 00:00:00 engine.py:123] GPU KV cache size: 200,000 tokens\n"
        "INFO 11-29 00:00:01 engine.py:124] Maximum concurrency for 131072 tokens per request: 1.52x\n"
    )
    cap = pick.parse_vllm_startup_capacity(capacity_text)
    check(cap["max_model_len"] == 65536, "parse startup command max-model-len")
    check(cap["kv_cache_tokens"] == 200000, "parse GPU KV cache size with comma grouping")
    check(
        cap["maximum_concurrency"] == {"tokens_per_request": 131072, "concurrency": 1.52},
        "parse Maximum concurrency tokens-per-request line",
    )
    try:
        pick.parse_vllm_startup_capacity("no capacity lines here")
    except ValueError:
        pass
    else:
        raise AssertionError("capacity parser must fail closed when neither startup line exists")

    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td)
        (p / "probe.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
        (p / "turns.json").write_text(json.dumps({"turn_counts": counts}), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(HERE / "c_baseline_pick_jobs.py"), str(p / "probe.json"), str(p / "turns.json"), "--json"],
            capture_output=True, text=True,
        )
        check(r.returncode == 0, f"CLI failed: {r.stderr}")
        cli = json.loads(r.stdout)
        check(cli["selected_jobs"] == 3, "CLI JSON selected jobs")

    print("c_baseline_pick_jobs self-test: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
