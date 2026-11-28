# STOPPING RULE — Study 2 primary (frozen 2026-11-29 04:00 Asia/Taipei)

**Frozen before analysis peek:** row count at seal = **160** arm-rows on disk (`wc -l data/holdout/rows.jsonl`, 2026-11-28T19:57:29Z). **No agent outcome peek** after this stamp (counts/tmux only). **Prior deviation:** commit `c71cf984e` included partial primary rows in git before 04:00 blinding — treated as contaminated peek; not used for inferential claims.

## Throughput plan

- **Pause** `holdout_unanswerable` and **any ablation** until primary writer stops (no parallel 0.5B jobs).
- Estimated **~58 arm-rows/h** with single writer → full **450** ≈ **09:50 Taipei** if uninterrupted.
- Hard **writer stop:** **min(full completion, 2026-11-29 10:00 Asia/Taipei)** — terminate tmux `study2-holdout` at 10:00 if still running.

## Primary population (inferential)

1. **Intended:** all `holdout_answerable_ids` in **fixed bank order** (150 task IDs from seed **137**; tasks iid conditional on generator, order fixed in `tasks_study2.json`).
2. **Actual at analysis:** every task with **all three arms** present: `MAJ3`, `SELF_REFINE`, `VACANT` (exactly one row each).
3. **Exclude:** any task with fewer than three arm rows (writer stopped mid-task, harness crash, or manual kill). **No imputation.**
4. If **n_tasks < 150** at stop: **protocol deviation** — report exact **n**; McNemar still valid on paired complete tasks but **power reduced** (note for post-hoc review).

## Analysis endpoint (hashed)

| Artifact | SHA256 |
|----------|--------|
| `recompute_study2.py` | `61bae31c0989919b912ef6fedcc6dda583f05a472b7af25a0d5c641f379a07ff` |
| `checks_study2.py` (running primary scorer) | `67129c53f3d3647c65d5912df05512061b56e81649d80939f702ae7cbaadffba` |
| `harness_study2.py` (on-disk; live PID = pre-split bytecode) | `fd3535aa9b8203254f61f1b190848356d3b0c0ded67c637361a2d585b195f810` |
| `rescore_strict_oracle.py` | `4d13f007d09e6ed467e776bc134f958533def84a9c2bc4150255af8d741add43` |
| `checks_study2_strict.py` | `2116a908413edd92b07bb0dae20032faa469416bc6270820eb5ac5abc2bc11fb` |
| `data/tasks_study2.json` | `8ffb5aa87a1997567ae08bedd6cc5f361ea00c674d4424abc3577abac9207c9f` |
| `data/BANK_SHA256.json` | `425585c02991544f7dc20a430157c6473ea8a5f81a9c2fde2bca7e88433748a0` |

**Command (post-stop only):**

```bash
cd research/trust-delivery-lift/round2/study2
../../.venv/bin/python recompute_study2.py \
  --rows data/holdout/rows.jsonl \
  --bank data/tasks_study2.json \
  --out data/holdout_summary.json \
  --finalize
```

## Scoring rules (rows on disk)

| Field | Rule |
|-------|------|
| `oracle_whole_success` | Harness: `oracle_whole(final)` iff `shipped` and `answerable` (see `checks_study2.py` at hash above). |
| `shipped` / `escalated` | Contract `eval_clauses` all PASS → ship; else VACANT/arms escalate per arm logic. |
| `false_release` | `shipped and not oracle_whole_success`. |
| Missing row for an arm | Task **dropped** from McNemar pairing; counted in `n_tasks_incomplete`. |
| Harness error / kill mid-task | No row for that arm → incomplete triplet. **No row = not scored.** |

## McNemar

- **Primary:** VACANT vs MAJ3, `oracle_whole_success`, paired on complete tasks only, `mcnemar_exact(b,c)` two-sided α=0.05.
- **Secondary (exploratory):** VACANT vs SELF_REFINE (same pairing).
- **Mechanistic (exploratory):** VACANT final vs ONE+gate proxy on VACANT rows (within-row paired).

## Post-primary only (exploratory / post-hoc)

| Run | When | n |
|-----|------|---|
| `holdout_unanswerable_ids` | After primary stops | 20 tasks × arms MAJ3, VACANT |
| Ablation RESAMPLE3 vs VACANT_FIXED | After primary stops | **First 40** answerable IDs (fixed subset) |

Hashes for ablation spec written at run time to `exploratory_ablation/data/SPEC_SHA256.json`.

## Blinding during run

- Monitor **`data/holdout/ROW_COUNT.txt`** and `wc -l` only.
- **Do not** commit `data/holdout/rows.jsonl` until primary stop (gitignored during run).