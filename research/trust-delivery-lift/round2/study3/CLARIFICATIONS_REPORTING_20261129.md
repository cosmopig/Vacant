# Study 3 — reporting clarifications (2026-11-29 09:00 Asia/Taipei, before outcomes)

**Frozen design unchanged** (`FREEZE_SHA256.json`, commit `272a54489`).

## Arm parity (from `harness_study3.py` `6273390e…`)

| Arm | Rounds | Re-gating | Parse fail | Repair temp | `max_new_tokens` |
|-----|--------|-----------|------------|-------------|------------------|
| **VACANT_FIXED** | 1 greedy + up to **2** repairs (`max_extra=2`) | `eval_clauses` after each `merge_patch` | empty patch → **break**, keep draft, ESCALATE if still fail | **0.2** | **400** (`repair_prompts.REPAIR_CAP`) |
| **RESAMPLE_PATCH** | 1 greedy + up to **2** resamples | same | same | **0.7** | **400** |
| **GATE_ONLY** | **1** call only | none | empty call1 → ESCALATE | greedy default | **400** |

**Primary comparison:** VACANT_FIXED vs RESAMPLE_PATCH differ in **prompt** (`repair_prompts.py` `9b693b80…`) and **temperature**; shared `max_extra`, cap, merge and re-gate logic. If realized **calls/tokens/CPU** diverge, label primary **CONFOUNDED**.

## Execution order

`run_study3.sh`: arms `GATE_ONLY,VACANT_FIXED,RESAMPLE_PATCH`. Harness loops **tasks in bank order**, then arms in that list order.

## Falsifiers (reporting split)

1. **Direction (not falsified):** VACANT wins only if discordant **c>b** on **both** lenient and strict shipped-correct; **b=c=0** or ties → **not a win**.
2. **Significance:** exact McNemar **p<0.05** reported separately (not a win without direction).

**Falsifier 2:** prereg pooled repair arms; disclose; judge **VACANT_FIXED repaired-then-shipped** false-release vs **5%** with Wilson 95% CI; also **all shipped** and **all rows** per arm.

## Censoring

Hard stop generation **10:45 Asia/Taipei**; analyze **complete triplets** only; report cutoff task index and **MDE ~12–15 pp** at n≈60 failed-gate cohort.

## Scope

`s3_hold_*` answerable synthetic items only. **GATE_ONLY** = descriptive no-repair baseline. Prompts frozen at freeze; **no per-arm dev prompt edits** after freeze (shared `repair_prompts.py`).