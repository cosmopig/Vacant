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

HISTOGRAM_606 = {
    "2": 2, "3": 2, "4": 20, "5": 102, "6": 42, "7": 44, "8": 39, "9": 51,
    "10": 33, "11": 42, "12": 33, "13": 31, "14": 32, "15": 25, "16": 22,
    "17": 26, "18": 12, "19": 6, "20": 11, "21": 9, "22": 2, "23": 7,
    "24": 3, "25": 3, "26": 4, "27": 2, "31": 1,
}
E4B_CTX5000 = [9.4, 12.1, 13.5, 15.7, 20.0, 24.2]
E4B_CTX21000 = [19.5, 31.5, 43.4, 55.6, 79.0, 98.2]
G12B_CTX5000 = [16.7, 23.0, 27.4, 33.4, 45.7, 57.2]
G12B_CTX21000 = [44.3, 74.0, 104.3, 134.7, 197.2, 255.4]
Q27B_FP8_CTX5000 = [12.7, 16.1, 21.3, 24.8, 33.1, 41.2]
Q27B_FP8_CTX21000 = [24.0, 52.8, 90.7, 111.6, 162.1, 210.4]
LEVELS = [1, 2, 3, 4, 6, 8]


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def probe_rows(ctx5000: list[float], ctx21000: list[float]) -> list[dict]:
    rows = []
    for jobs, fast, slow in zip(LEVELS, ctx5000, ctx21000):
        rows.append({"ctx_tokens": 5000, "concurrency": jobs, "n": 2, "errors": 0, "mean_s": fast})
        rows.append({"ctx_tokens": 21000, "concurrency": jobs, "n": 2, "errors": 0, "mean_s": slow})
    return rows


def counts() -> list[int]:
    return pick.turn_counts_from_obj({"histogram": HISTOGRAM_606})


def main() -> int:
    # E4B smoke probe numbers from the 2026-11-29 decision input. There is no 12 s
    # gate anymore: jobs=3 is the maximum level whose estimated 600 s hit rate is <=35%.
    e4b = pick.choose_jobs(probe_rows(E4B_CTX5000, E4B_CTX21000), counts())
    check(e4b["selected_jobs"] == 3, f"E4B smoke numbers must select jobs 3, got {e4b['selected_jobs']}")
    expected_rates = {1: 0.002, 2: 0.069, 3: 0.272, 4: 0.447, 6: 0.650, 8: 0.723}
    for lv in e4b["levels"]:
        want = expected_rates[lv["jobs"]]
        check(abs(lv["cap_rate_estimate"] - want) < 0.001,
              f"E4B jobs {lv['jobs']} cap rate {lv['cap_rate_estimate']} != smoke estimate {want}")
    lv3 = next(x for x in e4b["levels"] if x["jobs"] == 3)
    check(lv3["mean_latency_by_ctx_s"] == {"5000": 13.5, "21000": 43.4},
          "both probed latency rows must remain in the descriptive output")
    check(abs(lv3["latency_upper_envelope_s"] - 43.4) < 1e-9,
          "upper-envelope latency is descriptive output, not a gate")

    # 12B smoke probe numbers from the 2026-11-29 decision input: jobs=1 is the
    # only level under the 35% ceiling-hit limit; jobs=2 already reaches 58.6%.
    g12b = pick.choose_jobs(probe_rows(G12B_CTX5000, G12B_CTX21000), counts())
    check(g12b["selected_jobs"] == 1, f"12B smoke numbers must select jobs 1, got {g12b['selected_jobs']}")
    g12b_expected_rates = {1: 0.272, 2: 0.586, 3: 0.792, 4: 0.960, 6: 0.993, 8: 0.997}
    for lv in g12b["levels"]:
        want = g12b_expected_rates[lv["jobs"]]
        check(abs(lv["cap_rate_estimate"] - want) < 0.001,
              f"12B jobs {lv['jobs']} cap rate {lv['cap_rate_estimate']} != smoke estimate {want}")

    # 27B FP8 smoke numbers plus the observed A100 KV capacity and C=65536: jobs=1.
    q27 = pick.choose_jobs(
        probe_rows(Q27B_FP8_CTX5000, Q27B_FP8_CTX21000), counts(),
        kv_cache_tokens=72817, common_context_c=65536,
    )
    check(q27["selected_jobs"] == 1, f"27B FP8 smoke numbers must select jobs 1, got {q27['selected_jobs']}")
    q_lv1 = next(x for x in q27["levels"] if x["jobs"] == 1)
    q_lv2 = next(x for x in q27["levels"] if x["jobs"] == 2)
    check(q_lv1["kv_required_tokens"] == 65536 and q_lv1["kv_ok"] is True, "jobs=1 must fit KV=72817 at C=65536")
    check(q_lv2["kv_required_tokens"] == 131072 and q_lv2["kv_ok"] is False, "jobs=2 must not fit KV=72817 at C=65536")

    # Isolate the KV condition from the ceiling-hit rule: with artificially fast rows,
    # jobs=2 would otherwise pass but must be rejected when 2*C exceeds KV capacity.
    fast_rows = [
        {"ctx_tokens": 5000, "concurrency": 1, "n": 2, "errors": 0, "mean_s": 1.0},
        {"ctx_tokens": 21000, "concurrency": 1, "n": 2, "errors": 0, "mean_s": 1.0},
        {"ctx_tokens": 5000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 1.0},
        {"ctx_tokens": 21000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 1.0},
    ]
    kv_only = pick.choose_jobs(fast_rows, [1], kv_cache_tokens=72817, common_context_c=65536)
    check(kv_only["selected_jobs"] == 1, "KV capacity alone must reject jobs=2 when 2*C exceeds capacity")
    no_kv = pick.choose_jobs(fast_rows, [1])
    check(no_kv["selected_jobs"] == 2, "omitting the optional KV pair preserves the uncapped memory condition")
    try:
        pick.choose_jobs(fast_rows, [1], kv_cache_tokens=72817)
    except ValueError:
        pass
    else:
        raise AssertionError("supplying KV capacity without common context C must fail closed")

    # Strict > 600 accounting: 40 turns at 15 s is exactly 600 and does not hit; 41 does.
    strict_rows = [
        {"ctx_tokens": 5000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 10.0},
        {"ctx_tokens": 21000, "concurrency": 2, "n": 2, "errors": 0, "mean_s": 9.0},
        {"ctx_tokens": 5000, "concurrency": 4, "n": 2, "errors": 0, "mean_s": 10.0},
        {"ctx_tokens": 21000, "concurrency": 4, "n": 2, "errors": 0, "mean_s": 15.0},
    ]
    strict = pick.choose_jobs(strict_rows, [10, 40, 41])
    lv4 = next(x for x in strict["levels"] if x["jobs"] == 4)
    check(lv4["cap_hit_n"] == 1 and abs(lv4["cap_rate_estimate"] - 1 / 3) < 1e-9,
          "strict > 600 cap accounting")

    # Errors make a level ineligible; if every remaining level exceeds the cap-rate
    # rule, selected_jobs is null and the CLI exits nonzero.
    bad = [
        {"ctx_tokens": 5000, "concurrency": 1, "n": 1, "errors": 0, "mean_s": 700.0},
        {"ctx_tokens": 21000, "concurrency": 1, "n": 1, "errors": 0, "mean_s": 700.0},
        {"ctx_tokens": 5000, "concurrency": 2, "n": 1, "errors": 1, "mean_s": 1.0},
        {"ctx_tokens": 21000, "concurrency": 2, "n": 1, "errors": 0, "mean_s": 1.0},
    ]
    out_bad = pick.choose_jobs(bad, [1])
    check(out_bad["selected_jobs"] is None, "error/cap-failing levels must fail closed")

    try:
        pick.choose_jobs(strict_rows[:1], [1])
    except ValueError:
        pass
    else:
        raise AssertionError("a jobs level missing one preregistered context row must fail closed")

    text = '{"ctx_tokens":21000,"concurrency":2,"n":1,"errors":0,"mean_s":8.0}\n' \
        + 'PROBE_DONE {"model":"m","rows":[{"ctx_tokens":21000,"concurrency":4,"n":1,"errors":0,"mean_s":7.0}]}\n'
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
        rows = probe_rows(E4B_CTX5000, E4B_CTX21000)
        (p / "probe.json").write_text(json.dumps({"rows": rows}), encoding="utf-8")
        (p / "turns.json").write_text(json.dumps({"histogram": HISTOGRAM_606}), encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(HERE / "c_baseline_pick_jobs.py"), str(p / "probe.json"), str(p / "turns.json"), "--json"],
            capture_output=True, text=True,
        )
        check(r.returncode == 0, f"CLI failed: {r.stderr}")
        cli = json.loads(r.stdout)
        check(cli["selected_jobs"] == 3, "CLI JSON selected jobs for E4B numbers")
        r = subprocess.run(
            [
                sys.executable, str(HERE / "c_baseline_pick_jobs.py"), str(p / "probe.json"), str(p / "turns.json"),
                "--kv-cache-tokens", "72817", "--common-context-c", "65536", "--json",
            ],
            capture_output=True, text=True,
        )
        cli2 = json.loads(r.stdout) if r.stdout.strip().startswith("{") else {}
        check(r.returncode == 0 and cli2.get("selected_jobs") == 1, "CLI accepts the paired KV arguments and applies the KV rule")
        r = subprocess.run(
            [sys.executable, str(HERE / "c_baseline_pick_jobs.py"), str(p / "probe.json"), str(p / "turns.json"),
             "--kv-cache-tokens", "72817"],
            capture_output=True, text=True,
        )
        check(r.returncode == 2, "CLI rejects KV capacity without common context C")

    print("c_baseline_pick_jobs self-test: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
