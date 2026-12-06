# PREREG — Study 2 invoice reconciliation (frozen before holdout generation)

**Design caveat (disclosed):** Bank and clauses designed **after** Study 1 null. Fresh seed and SHA256 before any holdout execution.

## Hypothesis (testable)

Clause-targeted repair + ESCALATE on exhausted budget improves **whole-deliverable oracle success** vs MAJ3 at 0.5B when visible clauses **fail often enough** to activate repair (target activation ≥15%).

## Bank

- **Generator:** `generate_study2_bank.py` (2–4 line items, qty×price, discount, tax rate, distractors).
- **Seed:** `137` (fixed).
- **Splits:** `dev_ids` n=20; `holdout_answerable_ids` n=150; `holdout_unanswerable_ids` n=20.
- **SHA256:** `data/study2/BANK_SHA256.json` recorded **after** `tasks_study2.json` is generated, **before** holdout harness.

## Dev calibration (dev only)

- Greedy **ONE** arm on 20 dev tasks; acceptable oracle rate **20–65%**.
- Frozen rule: adjust `avg_lines` in generator (dev reroll only) until window met; record `CALIBRATION_DEV.json`.

## Contract (requester-declared; harness does not compute derived totals for model)

Clauses (each PASS/FAIL, failure unlocks implicated fields):

1. `line_arith`: per line `qty * unit_price ≈ line_total` (±0.01)
2. `subtotal_sum`: Σ line_total = subtotal
3. `tax_calc`: `round(subtotal * tax_rate, 2) = tax`
4. `total_calc`: `subtotal + tax - discount = total`
5. `date_order`: `due_date >= invoice_date`
6. `source_grounding`: each scalar in `source_text`

**Ship:** all clauses PASS. **Else:** VACANT may repair unlocked fields only (≤**2** follow-up calls after initial). **After budget → ESCALATE** (not ship).

## Arms (≤3 calls/doc)

| Arm | Description |
|-----|-------------|
| MAJ3 | 3× full JSON, field majority merge |
| SELF_REFINE | 1× JSON + 1× free-form self-check prompt (model discretion) |
| VACANT | Clause-targeted micro-edits + ESCALATE |
| BLIND | optional: 2× independent (exploratory) |

## Primary

- **Population:** `holdout_answerable_ids` (answerable only)
- **Outcome:** `oracle_whole_success` on shipped JSON (non-ESCALATE)
- **Contrast:** VACANT vs MAJ3, exact McNemar two-sided **α=0.05**
- **Writer:** single process, `data/study2/holdout/run.jsonl` append-only

## Secondary (pre-declared, exploratory label on peek)

- VACANT vs SELF_REFINE McNemar
- False-release among **shipped**
- ESCALATE rate
- Repair activation rate; conditional repair gain; right→wrong regressions
- Utility grid (λ∈{1,3,10}, c∈{0,0.5})

## Falsifiers

1. **Activation <15%** → report mechanism **dormant**; no win claim.
2. **Primary McNemar not significant** → **honest null** (AMEND1: no “effective” wording).