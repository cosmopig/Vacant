# trust-delivery-lift 結果報告

**分支：** `research/trust-delivery-lift`  
**模型：** Qwen2.5-0.5B-Instruct CPU（invoice Study 1 & 2）；filing 見附錄  
**截止目標：** 2026-11-29 12:00 Asia/Taipei  

## English abstract (headline)

**Study 1 (invoice v1):** Did **not** test **repair efficacy** (**0%** repair activation, **0%** ESCALATE). It measured **contract coverage** on a **check-blind** spec: visible pass **⊄** oracle (**~25%** silent false-release among visible-pass deliveries; all oracle gaps on **`vendor` identity**). **Pre-registered McNemar VACANT vs MAJ3** — **b=0, c=1, p=1.0** on both **fenced n=54** and **sensitivity n=128** (same discordant pattern, **no directional sensitivity**). **Not** a delivery-accuracy lift.

**Value at v1:** **Where judgment lives** (frozen clauses + replayable rows), **honest null**, **coverage gap** diagnosis — not whole-deliverable improvement at 0.5B.

**Study 2:** Primary holdout **in progress** (blind count-only until stop). Headline McNemar **TBD** — see §5 placeholders.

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

**Status (2026-11-29 ~04:00 Taipei):** single-writer primary running; **unanswerable + ablation paused** (CPU). Stopping rule: `round2/study2/PREREG_STOPPING_20261129.md` (hashed analysis, **blind until stop**).

### Where judgment lives (Study 2)

| Locus | Owner | Study 2 status |
|-------|--------|----------------|
| Clause set / tolerances | Prereg + generator (`PREREG_STUDY2.md`, seed **137**) | Frozen before bank SHA256 |
| Ship / ESCALATE | In-harness `eval_clauses` (`checks_study2.py`) | **Not** independent third-party compiler |
| Oracle / headline success | `oracle_whole` in same package | Post-prereg normalization deviation (`8a20fa5d`) |
| Baseline design | Harness author (MAJ3 merge, VACANT repair caps) | Documented confounds — see deviations |
| Scorer sensitivity | Strict string oracle (`checks_study2_strict.py`) | Post-stop 0-CPU rescore only |
| Independent contract test | Filing track had blind authors (~48% agree) | **Study 2: no separate independent contract** — scope is in-repo clause executor only |

### Reproducibility (Study 2)

| Item | Value |
|------|--------|
| Bank seed | 137; order = `holdout_answerable_ids` in `tasks_study2.json` |
| Primary scorer hash | `checks_study2.py` → `67129c53…` (see `STUDY2_DEVIATIONS.md`) |
| Analysis script | `recompute_study2.py` → `61bae31c…` + `--finalize` |
| Monitor during run | `monitor_holdout_count.sh` → `data/holdout/ROW_COUNT.txt` (**counts only**) |
| Partial git peek | `c71cf984e` committed rows pre-blind — **not** used for inferential claims after 04:00 seal |

### Primary results (fill after stop — placeholders)

| Quantity | MAJ3 | SELF_REFINE | VACANT |
|----------|------|-------------|--------|
| n_tasks (complete triplets) | **TBD** | **TBD** | **TBD** |
| Oracle success rate [Wilson 95%] | **TBD** | **TBD** | **TBD** |
| ESCALATE rate | **TBD** | **TBD** | **TBD** |
| False-release among shipped | **TBD** | **TBD** | **TBD** |
| Mean calls | **TBD** | **TBD** | **TBD** |

| Contrast | b | c | p | n_paired |
|----------|---|---|---|----------|
| VACANT vs MAJ3 (primary) | **TBD** | **TBD** | **TBD** | **TBD** |
| VACANT vs SELF_REFINE (secondary) | **TBD** | **TBD** | **TBD** | **TBD** |

**Mechanism (VACANT, exploratory):** repair activation **TBD**; right→wrong **TBD**; ONE+gate proxy McNemar **TBD**. If VACANT beats MAJ3, headline must note **confounded** (greedy draft + repair vs 3× sampled MAJ3).

**Power / stopping:** Population = tasks with all three arms at **min(150, writer stop at 10:00 Taipei)**. If **n_tasks &lt; 150**, report deviation + reduced power (no “effective” wording per AMEND1).

### Protocol deviations (implementation + analysis)

Full text: `round2/study2/STUDY2_DEVIATIONS.md`.

| Dev | Interpretation |
|-----|----------------|
| **(a) VACANT** | Whole-doc replace, `unlock[:6]`, `{}` clobber, repair `max_new_tokens=200` |
| **(b) MAJ3** | Weak merge → primary **confounded** if VACANT wins |
| **(c) SELF_REFINE** | Always 2nd call |
| **(d) Scorer** | Dev-informed oracle; contract/oracle mismatch |
| **(e) Stopping** | Wall clock 10:00 Taipei or full bank; incomplete triplets excluded |

### Post-primary only (exploratory)

| Run | n | Label |
|-----|---|--------|
| Unanswerable ESCALATE gate | 20 tasks | Prereg secondary; **paused until primary stops** |
| RESAMPLE3 vs VACANT_FIXED | **40** answerable IDs | Post-hoc ablation; falsifier for repair narrative |

**Strict-oracle sensitivity:** `rescore_strict_oracle.py` → Δ lenient vs strict rates **TBD**.

```bash
# After primary stop only:
cd research/trust-delivery-lift/round2/study2
python3 recompute_study2.py --rows data/holdout/rows.jsonl --out data/holdout_summary.json --finalize
python3 rescore_strict_oracle.py --rows data/holdout/rows.jsonl --out data/strict_oracle_sensitivity.json
```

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