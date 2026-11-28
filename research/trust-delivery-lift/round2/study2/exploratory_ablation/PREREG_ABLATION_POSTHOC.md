# POST-HOC exploratory ablation (after Study 2 primary completes)

**Not inferential.** Falsifier: RESAMPLE3 ≥ VACANT_FIXED ⇒ effect is contract gating + retries, not targeted repair.

| Arm | ≤3 calls | Behavior |
|-----|----------|----------|
| RESAMPLE3 | yes | Greedy draft; up to 2× fresh T=0.7 full resamples; ship first contract-pass; else ESCALATE |
| VACANT_FIXED | yes | Greedy draft; field-locked merge on unlock set (no `[:6]`); repair `max_new_tokens=400`; keep prior doc on parse fail |

**Subset:** first 70 `holdout_answerable_ids` if CPU tight (recorded in `SPEC_SHA256.json` at run time).

**Output:** `exploratory_ablation/data/rows.jsonl` (separate from primary holdout).