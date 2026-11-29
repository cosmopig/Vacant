# PREREG — Study 3 mini repair test (frozen before any Study 3 row)

**Rationale:** Study 2 `repair untested` = **implementation failure** (`{}` clobber). Study 3 tests **fixed repair** vs **blind field resample** on **fresh** items (generator seed **271**, disjoint from Study 2 holdout).

## Arms (≤3 calls, `max_new_tokens=400`)

| Arm | Behavior |
|-----|----------|
| **VACANT_FIXED** | Greedy draft; on fail: up to 2 repairs with **failing clause + evidence lines**; **patch-only** unlock fields; **no `{}` overwrite**; parse fail → **keep draft, ESCALATE** |
| **RESAMPLE_PATCH** | Same cap; same **frozen passing fields**; **no clause/evidence**; T=0.7 resample **unlock fields only** |
| **GATE_ONLY** | Greedy draft; fail → **ESCALATE** (0 repair calls) |

## Bank

- Generator: `generate_study2_bank.generate` (same clause geometry as Study 2).
- **Seed 271**; **120** answerable IDs `s3_hold_000…`; **10** dev `s3_dev_000…` (prompt tuning **≤10 dev only**, before SHA256 freeze).
- **Never** reuse Study 2 `s2_hold_*` IDs.

## Primary population

- Tasks where **call-1 draft fails** `eval_clauses` (**failed-gate drafts**), both arms complete, paired.
- Outcome: **shipped ∧ oracle** (lenient); duplicate analysis under **strict** oracle.

## Primary test

- **McNemar exact** two-sided α=0.05: **VACANT_FIXED vs RESAMPLE_PATCH**, lenient shipped-correct; repeat for strict.

## Pre-registered falsifiers (VACANT_FIXED **fails** if any)

1. Does **not beat** RESAMPLE_PATCH on shipped-correct (**strict and lenient** McNemar direction: fewer discordant wins for VACANT_FIXED).
2. **False-release** among **new shipments** (all Study 3 shipped rows, both repair arms) **> 5%**.

Also report: ESCALATE→false-release proxy, field-level regressions (draft oracle ok → final oracle fail).

## Power (honest)

- Target **~60** failed-gate drafts from **≤120** items. Detects **~12–15 pp** gaps only; smaller effects unresolved.

## Stop rule

- Generation hard stop **2026-11-29 10:45 Asia/Taipei**; analyze **complete pairs** only.
- Freeze commit deadline **09:15 Asia/Taipei** else **skip Study 3** (logged in REPORT).