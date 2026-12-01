"""Before freezing a run: how long does the longest single generation take?

Not run in this repository (tests use a local fake endpoint). One call (or --repeats calls) with a
prompt unrelated to pilot W that asks for a long answer, at max_tokens 8192 and the run's other
sampling parameters. Reports wall time, completion tokens and tok/s per call, and
recommended_timeout_s = ceil(longest wall time x 2). Writes <out-dir>/max_gen.json and
<out-dir>/max_gen_calls.jsonl.

Usage: python pilot_w/measure_max_gen.py --base-url URL --model ID --out-dir DIR --timeout-s S
       --temperature T --top-p P --top-k K --repeat-penalty R --seed N [--max-tokens 8192]
       [--disable-thinking] [--repeats 1]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import pw_run_model  # noqa: E402

LONG_PROMPT = ("Write a very long, detailed travel guide to an imaginary island: its history, twelve towns, "
               "food, weather by month, and a day-by-day itinerary for three weeks. Do not stop early.")
MAX_TOKENS = 8192


def measure(client: pw_run_model.Client, repeats: int = 1) -> dict:
    rows = []
    for i in range(repeats):
        rec = client.call(LONG_PROMPT, {"arm": "measure", "case_id": f"long_{i + 1}", "handoff": "measure",
                                        "call": "measure"})[1]
        ct = (rec.get("usage") or {}).get("completion_tokens")
        rows.append({"call_index": rec["call_index"], "status": rec["status"], "wall_s": rec["wall_s"],
                     "completion_tokens": ct, "finish_reason": rec["finish_reason"],
                     "tok_per_s": round(ct / rec["wall_s"], 3) if isinstance(ct, int) and rec["wall_s"] > 0 else None})
    ok = [r for r in rows if r["status"] == "ok"]
    longest = max((r["wall_s"] for r in ok), default=None)
    return {"calls": rows, "longest_wall_s": longest,
            "tok_per_s_at_longest": next((r["tok_per_s"] for r in ok if r["wall_s"] == longest), None),
            "recommended_timeout_s": None if longest is None else math.ceil(longest * 2),
            "rule": "recommended_timeout_s = ceil(longest_wall_s * 2)",
            "hit_max_tokens": any(r["finish_reason"] == "length" for r in ok)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    pw_run_model.add_endpoint_args(ap, max_tokens_default=MAX_TOKENS)
    ap.add_argument("--repeats", type=int, default=1)
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    client = pw_run_model.Client(a.base_url, a.model, pw_run_model.sampling_from(a),
                                 pw_run_model.fresh_log(os.path.join(a.out_dir, "max_gen_calls.jsonl")), a.timeout_s, a.api_key_env)
    started = pw_run_model.now()
    res = measure(client, a.repeats)
    rep = {"started_at": started, "ended_at": pw_run_model.now(), "base_url": client.base, "model": a.model,
           "sampling": pw_run_model.sampling_from(a), "endpoint_model_ids": client.model_ids(), **res}
    with open(os.path.join(a.out_dir, "max_gen.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True, ensure_ascii=False)
        fh.write("\n")
    print(json.dumps({k: rep[k] for k in ("longest_wall_s", "tok_per_s_at_longest", "recommended_timeout_s")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
