#!/usr/bin/env python3
"""EXPLORATORY: ONE call-1 costs from VACANT rows; strict false-release."""
from __future__ import annotations

import json
from pathlib import Path


def main() -> None:
    rows = [json.loads(l) for l in Path(__file__).parent.joinpath("data/holdout/rows.jsonl").read_text().splitlines() if l.strip()]
    vac = [r for r in rows if r["arm"] == "VACANT"]
    # ONE proxy: first call only from VACANT (single-call rows = call1 only; else approximate)
    call1_cpu = []
    call1_tok = []
    for r in vac:
        if r["n_calls"] == 1:
            call1_cpu.append(r["cpu_seconds"])
            call1_tok.append(r["prompt_tokens"] + r["completion_tokens"])
        else:
            # split unavailable; use mean per-call estimate
            call1_cpu.append(r["cpu_seconds"] / r["n_calls"])
            call1_tok.append((r["prompt_tokens"] + r["completion_tokens"]) / r["n_calls"])
    draft_oracle = sum(1 for r in vac if r.get("draft_oracle_success"))
    shipped = [r for r in vac if r.get("shipped")]
    one_ship_oracle = draft_oracle  # same as draft when no repair changes outcome
    out = {
        "label": "EXPLORATORY",
        "ONE_proxy_from_VACANT_n150": {
            "lenient_oracle_correct_k": draft_oracle,
            "shipped_k": len(shipped),
            "ungated_ONE_would_ship_if_contract_pass_k": sum(1 for r in vac if r.get("visible_all_pass")),
            "false_release_lenient_k_shipped": sum(1 for r in shipped if r.get("false_release")),
            "false_release_strict_k_shipped": sum(1 for r in shipped if r.get("false_release_strict")),
            "mean_call1_cpu_seconds_est": sum(call1_cpu) / len(call1_cpu),
            "mean_call1_tokens_est": sum(call1_tok) / len(call1_tok),
        },
        "live_harness_note": "Study2 primary PID used bytecode at start; on-disk harness_study2.py sha fd3535aa9b8203254f61f1b190848356d3b0c0ded67c637361a2d585b195f810; frozen primary scorer checks_study2.py 67129c53…",
    }
    p = Path(__file__).parent / "data" / "exploratory_one_costs.json"
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out["ONE_proxy_from_VACANT_n150"], indent=2))


if __name__ == "__main__":
    main()