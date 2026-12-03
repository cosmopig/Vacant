# Study 2 — protocol deviations (frozen holdout not restarted)

**Artifact hashes (running holdout):**

| File | SHA256 |
|------|--------|
| `checks_study2.py` | `67129c53f3d3647c65d5912df05512061b56e81649d80939f702ae7cbaadffba` |
| `harness_study2.py` | `95032bb37fe2556b0c01bb67d1d49f0fda7da9ca77e7a5cbb820ee3ddccb6588` |

**Commit `8a20fa5dc`:** 2026-11-28T18:05:24Z (oracle normalization + calibration). Tmux `study2-holdout` started **same second**; append rows **after** this commit.

## a) VACANT implementation ≠ prereg narrative

- Repair rounds **replace whole `doc`** from `parse_json_delivery(r.text)` — **no field-lock merge**.
- Unlock list truncated: `sorted(unlock)[:6]`.
- Parse failure → `{}` can **clobber** prior doc before retry 2.
- Repair calls: **`max_new_tokens=200`** (may truncate multi-line JSON).

## b) MAJ3 weakened / confounded baseline

- Three samples **T=0.7** only (no greedy anchor).
- Scalar merge: string `Counter` → **10.0 vs 10.00** splits; falsy values dropped.
- **`line_items` = docs[0]** only — incoherent with merged scalars.

⇒ Primary VACANT vs MAJ3 may reflect **greedy vs stochastic sampling**, not targeted repair — headline must say **confounded** if VACANT wins.

## c) SELF_REFINE

- **Always** runs 2nd call (T=0.3) even when draft passes contract.
- **2 calls**, not 3 — can induce **right→wrong**.

## d) Scorer / contract mismatch

- Post-prereg **`oracle_whole` normalization** (vendor punctuation, float fields) in `8a20fa5dc` — **dev-informed** (not `avg_lines` only).
- **Contract vs oracle:** vendor normalization in oracle but `_in_source` case/substring; **line_items not in source_grounding**; raw substring grounding ⇒ **false-release not ~0 by construction**.

Sensitivity: `checks_study2_strict.py` + `rescore_strict_oracle.py` on saved `final` JSON (0 CPU).

## (e) Writer interruption

- **~21:00Z:** agent poll script used wrong epoch → primary killed at **188** arm-rows.
- **Restart:** append-only resume; bank completed **150 triplets** @ 450 rows (~22:43Z).