# trust-delivery-lift 結果報告

**分支：** `research/trust-delivery-lift`  
**模型：** Qwen2.5-0.5B-Instruct CPU（invoice Study 1 & 2）；filing 見附錄  
**截止目標：** 2026-11-29 12:00 Asia/Taipei  

## English abstract (headline)

**Study 1 (invoice v1):** Did **not** test **repair efficacy** (**0%** repair activation, **0%** ESCALATE). It measured **contract coverage** on a **check-blind** spec: visible pass **⊄** oracle (**~25%** silent false-release among visible-pass deliveries; all oracle gaps on **`vendor` identity**). **Pre-registered McNemar VACANT vs MAJ3** — **b=0, c=1, p=1.0** on both **fenced n=54** and **sensitivity n=128** (same discordant pattern, **no directional sensitivity**). **Not** a delivery-accuracy lift.

**Value at v1:** **Where judgment lives** (frozen clauses + replayable rows), **honest null**, **coverage gap** diagnosis — not whole-deliverable improvement at 0.5B.

**Study 2:** In progress — multi-line reconciliation bank, clause-targeted repair + ESCALATE (`round2/study2/`). See §5.

**Judgment relocation:** contract executor replay **100%** on filing offline; **independent contract authors ~48%** agreement (scripted, not external). **Filing online:** exploratory appendix only (gold-evidence **page_text** — not a shippable guarantee).

---

## Audit-trail erratum (peek ordering)

The fence addendum text *“frozen before any post-addendum read of confirmatory row outcomes”* is **overstated**.

| Event | SHA | UTC | What happened |
|-------|-----|-----|----------------|
| Full confirmatory summary committed | **`860d2518c`** | **~16:14Z** | `summary.json` + REPORT claiming **n=128** primary null |
| Fence addendum + `summary_fenced.json` | **`3f9ba8733`** | **~16:57Z** (doc **01:05+08**) | **K=95**; primary **n=54** |
| Final narrative | **`98517e06b` / `bbfc76d66`** | later | Filing compare + synthesis |

**Correct presentation:** **Primary (inferential)** = fenced tail **n=54** (hold_096–hold_149). **Sensitivity (exploratory, peeked)** = **n=128** (hold_022–hold_149). Both: McNemar VACANT vs MAJ3 **b=0, c=1, p=1.0** — retracting peek language does **not** change the directional conclusion.

---

## Where judgment lives

| Locus | Who decides | What | Residual risk (honest) |
|-------|-------------|------|-------------------------|
| **Acceptance contract** | Requester / benchmark operator (before any model run) | Field types, units, tolerances, opcode set, `owner_escalate` | Wrong or incomplete clauses → false release or false reject |
| **VACANT runtime** | Nobody (executor only) | `PASS` / `FAIL` / `ESCALATE` per clause | Semantics not resolved by executor |
| **ESCALATE queue** | Named reviewer | Disputes outside frozen clauses | Withheld delivery until resolved |
| **Held-out oracle** | Experiment runner only (post hoc) | Whether value matches gold | Never visible during run |
| **Independent contract authors** | **Scripted in-repo profiles** — **not** external requesters | Alternate clause sets | **47.9%** delivery agreement with primary |

---

## Study 1 — Invoice v1: contract coverage, not repair

| Concept | Study 1 result |
|---------|----------------|
| **Repair efficacy** | **Not measured** — **0%** `n_calls>1`, **0%** ESCALATE |
| **What was measured** | **Greedy-1 vs vote-of-3** under **incomplete** visible contract |
| **Contract coverage** | **~25%** false-release if ship on `visible_all_pass` (vendor clause = provenance only) |
| **Primary McNemar** | **n=54:** b=0,c=1,p=1.0 · **n=128 sensitivity:** b=0,c=1,p=1.0 |

Oracle rates (sensitivity n=128): VACANT **96/128**, MAJ3 **95/128** — exploratory only. Artifacts: `summary_fenced.json`, `FAILURE_ANATOMY_VACANT_EXPLORATORY.json`, `PREREG_HOLDOUT_FENCE_ADDENDUM_20261129.md`.

**Zombie contamination:** old-dir writer through hold_095; **`3240dc4a`** before seal — see fence manifest.

---

## Study 2 — Invoice reconciliation (fresh bank)

**Prereg & bank:** `round2/study2/PREREG_STUDY2.md`, seed 137, `data/BANK_SHA256.json` before holdout, dev calibration 55% greedy draft-oracle (20–65% window).

**Running artifacts (primary):** tmux `study2-holdout` → `data/holdout/rows.jsonl` (150 tasks × MAJ3, SELF_REFINE, VACANT). **Inferential McNemar withheld until 450 arm-rows** (`recompute_study2.py --complete`).

**Secondary:** `holdout_unanswerable_ids` (n=20, shared gate / ESCALATE) → `data/holdout_unanswerable/rows.jsonl` (separate file).

**Reproducibility:** frozen primary code hashes in `data/STUDY2_SPEC_SHA256.json`; commit `8a20fa5dc` (2026-11-28T18:05:24Z) same second as tmux start; strict-oracle sensitivity via `checks_study2_strict.py` + `rescore_strict_oracle.py` (0 CPU, post-run).

### Protocol deviations (frozen primary — do not restart)

Full text: `round2/study2/STUDY2_DEVIATIONS.md`. Summary:

| Dev | Effect on interpretation |
|-----|---------------------------|
| **(a) VACANT** | Whole-doc replace, `unlock[:6]`, `{}` clobber on parse fail, repair `max_new_tokens=200` |
| **(b) MAJ3** | 3× T=0.7, string majority, `line_items` from doc[0] → **primary confounded** (greedy+draft vs sampled vote) if VACANT wins |
| **(c) SELF_REFINE** | Always 2nd call; 2 not 3 calls → right→wrong risk |
| **(d) Scorer** | `oracle_whole` normalization post-prereg in `8a20fa5dc`; contract/oracle mismatch (vendor norm vs case-sensitive `_in_source`; line_items not source-grounded) |

**Post-primary exploratory ablation (labeled):** `exploratory_ablation/` RESAMPLE3 vs VACANT_FIXED — falsifier for “targeted repair” vs “gating + retries”.

*(Primary oracle rates, McNemar, utility grid, strict-oracle delta, and unanswerable ESCALATE rates appended when holdout completes.)*

---

## Appendix A — Filing online (exploratory only)

**Not in headline claims.** Offline typed audit on **qwen3.5-9b** used **gold-evidence `page_text`** — **leaky dev upper bound** (`FILING_OFFLINE_RESULT.md`), not full filing HTML.

**Online subset** (`subset_prereg_seed42.json`: 20 filings, 220 Q, seed 42):

| Model | Rows | Note |
|-------|------|------|
| 0.5B | 1188/1320 | stopped early |
| 1.5B | 1320/1320 | complete |

**1.5B filing-clustered bootstrap** (`filing_05b_vs_15b_exploratory.json`): e.g. TYPED_REFUSE zero-wrong filing rate **33%** [11%, 56%], false-release among delivered **38.3%**. Combined RULE+TYPED_REFUSE false-release **63.9%** (1.5B). **Does not** establish shippable small-model filing lift.

---

## Appendix B — Contract metrics (9b offline, leaky stub)

Catch ~74% on quote-pass-wrong; false reject ~5%; consensus coverage split documented in `PREREG_COVERAGE_SPLIT.md`. Not small-model delivery evidence.

---

## Synthesis and next experiment

**Synthesis:** Frozen contracts buy **replayable release decisions**; at 0.5B, **incomplete specs** dominate pass-but-wrong. Study 2 targets **full arithmetic clauses** so visible failure can **force repair or ESCALATE**.

**Parallel box-side probe (exploratory, external):** contract-compiled decoding on n=44: correct **5→17**, pass-but-wrong **4→27**; logprob AUROC ~0.56–0.60; dual-decode precision ~69% vs ~56% (self-consistency).

---

## 重現 (Study 1)

```bash
cd research/trust-delivery-lift/round2
../../.venv/bin/python recompute_fenced.py
../../.venv/bin/python audit_vacant_failure_anatomy.py
```

`CRITIQUE_LOG.md` · Study 2: `round2/study2/README.md` (after land).