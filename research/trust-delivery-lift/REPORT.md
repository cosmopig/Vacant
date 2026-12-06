# trust-delivery-lift 結果報告

**分支：** `research/trust-delivery-lift`  
**模型：** Qwen2.5-0.5B-Instruct CPU（invoice Study 1 & 2）；filing 見附錄  
**截止目標：** 2026-11-29 12:00 Asia/Taipei（Study 2 primary 修訂版 **2026-11-29 ~07:30 Asia/Taipei**）

## English abstract (headline)

**Study 1 (invoice v1):** **Repair was not tested** (**0%** `n_calls>1`, **0%** ESCALATE). Measured **contract coverage** on a check-blind spec: **25%** silent false-release among visible-pass deliveries (**32/128** shipped-with-visible-pass rows in sensitivity slice; all oracle gaps on **`vendor`**). Pre-registered McNemar **VACANT vs MAJ3**: **a=39,b=0,c=1,d=14,p=1.0** (fenced **n=54**); one discordant pair favoring VACANT, **not significant**. **Not** a delivery-accuracy lift.

**Study 2 (n=150 answerable, full triplets):** **Repair was not tested** — **76/76** repair firings end with **`final=={}`** (truncation/clobber) and **ESCALATE**; **`oracle_whole(final)` equals greedy draft (ONE) outcome on **150/150** tasks (`one_plus_gate_oracle_match_final_k=150`). Pre-registered McNemar **VACANT vs MAJ3**: oracle rates **73/150 vs 60/150** (+8.7 pp); **a=43, b=17, c=30, d=60, p=0.079** (**NS** at α=0.05). Discordant pairs favor VACANT, but **cannot claim accountability**: MAJ3 is a **weak baseline** (3× T=0.7 string merge, **trails greedy-1 by 8.7 pp** [13/150 tasks]). **Lenient-oracle** false-release among shipped **1/74 (1.4%)** VACANT; **strict-oracle** among same shipped **61/74 (82.4%)** — gate PASS ≠ strict whole-invoice correctness. **76/150 ESCALATE** (withhold, not oracle failure). Live primary harness pinned at commit **`8a20fa5dc`** (on-disk `harness_study2.py` SHA `fd3535aa…`).

**Study 3 (n=62 failed-gate cohort, fresh seed 271):** **Implemented** patch repair. Pre-registered McNemar **VACANT_FIXED vs RESAMPLE_PATCH** shipped-correct: lenient **a=1,b=9,c=1,d=51,p=0.021** → favors **RESAMPLE**; strict **a=0,b=0,c=0,d=62,p=1.0** — **exploratory** both-call-1-fail intersection (**n=59**) lenient **p=0.125** (**NS**), not a VACANT win. **Falsifier 1:** VACANT does **not** win under **both** oracles. **Falsifier 2 (prereg):** per-arm **lenient** shipped FR only — VACANT **2/60**, RESAMPLE **3/64** (upper CI **11–13%**; **do not** rule out **>5%**); **RESAMPLE repaired-only 2/11** [5.1%, 47.7%]. Primary **CONFOUNDED** (shared call cap, not equal realized cost); exploratory **n=120** in body.

**Filing / consensus (Study 1 context):** in-repo **scripted** alternate clause profiles — **not** external requesters. **No independent contract compiler for Study 2/3.**

---

## Audit-trail erratum (peek ordering)

| Event | SHA | UTC | What happened |
|-------|-----|-----|----------------|
| Full confirmatory summary committed | **`860d2518c`** | **~16:14Z** | `summary.json` + REPORT claiming **n=128** primary null |
| Fence addendum + `summary_fenced.json` | **`3f9ba8733`** | **~16:57Z** | **K=95**; primary **n=54** |
| Study 2 primary analysis | **`13a00464d`** | **~22:43Z** | 150 triplets; REPORT erratum **07:05 Taipei** fixes McNemar sign prose |

**Study 1 McNemar (primary n=54):** **a=39, b=0, c=1, d=14**, **p=1.0** — one discordant pair (shipped-correct lenient oracle), not significant. Sensitivity **n=128:** same **b,c** pattern per `summary_fenced.json`.

---

## Where judgment lives

| Locus | Who decides | What | Study 2 note |
|-------|-------------|------|----------------|
| **Clause set / tolerances** | Benchmark operator (`PREREG_STUDY2.md`, generator seed **137**) | Arithmetic + grounding clauses | Frozen before bank SHA256 |
| **Ship / ESCALATE** | In-harness `eval_clauses` (`checks_study2.py`) | PASS → ship; else budget → **ESCALATE** | **No** independent contract test |
| **ESCALATE disposition** | **`owner_escalate` / human reviewer** (named in prereg; **not run** in this CPU harness) | Withhold until reviewer resolves | Runtime only sets `escalated=True` |
| **Lenient oracle** | Same package (`oracle_whole`) | Headline success | Post-prereg normalization (**dev-informed**) |
| **Strict oracle sensitivity** | `checks_study2_strict.py` | String-exact rescore | Post-stop 0-CPU only |
| **Alternate clause profiles** | In-repo scripts (filing consensus experiment) | ~48% delivery agreement | **Not** Study 2; not external blind authors |

**Study 2: there is NO independently authored contract test** — only the frozen in-repo executor + post-hoc oracles.

---

## Study 1 — Invoice v1: contract coverage, not repair

| Concept | Result |
|---------|--------|
| **Repair efficacy** | **Not tested** |
| **Primary McNemar VACANT vs MAJ3** | **n=54:** a=39,b=0,c=1,d=14,p=1.0 · **n=128 exploratory:** b=0,c=1,p=1.0 |
| **False-release (visible pass → oracle fail)** | **~25%** among visible-pass shipped (vendor clause) |

Artifacts: `summary_fenced.json`, `PREREG_HOLDOUT_FENCE_ADDENDUM_20261129.md`.

---

## Study 2 — Invoice reconciliation

**Primary stop:** 2026-11-28T22:43Z, **150/150** complete triplets, **450** arm-rows. Stopping rule: `PREREG_STOPPING_20261129.md`.

### Reproducibility (full SHA256)

| Artifact | SHA256 |
|----------|--------|
| `checks_study2.py` | `67129c53f3d3647c65d5912df05512061b56e81649d80939f702ae7cbaadffba` |
| `harness_study2.py` (on-disk at report time) | `fd3535aa9b8203254f61f1b190848356d3b0c0ded67c637361a2d585b195f810` |
| **Live primary run** (git at tmux start) | commit **`8a20fa5dc`** (`STUDY2_DEVIATIONS.md`, `STUDY2_SPEC_SHA256.json`) |
| `recompute_study2.py` | `61bae31c0989919b912ef6fedcc6dda583f05a472b7af25a0d5c641f379a07ff` |
| `study2_report_metrics.py` | `cdaa5e5da2296cccb49ab1ed6f34c07c2efa9661aef8b91eafee673baec8bded` |
| `data/report_metrics.json` | `fe599438911458bbe191e89e1b6feab8ad1e3db162edf0c763dfcdfbba5ccfef` |
| `data/tasks_study2.json` | `8ffb5aa87a1997567ae08bedd6cc5f361ea00c674d4424abc3577abac9207c9f` |
| `data/BANK_SHA256.json` | `425585c02991544f7dc20a430157c6473ea8a5f81a9c2fde2bca7e88433748a0` |
| `data/holdout_summary.json` (frozen run) | `417e279d559a04c594303abc2f1d84c6352d68a07b3d05cd0d93401fd3bec4de` |

```bash
cd research/trust-delivery-lift/round2/study2
../../.venv/bin/python recompute_study2.py \
  --rows data/holdout/rows.jsonl --out data/holdout_summary.json --finalize
../../.venv/bin/python rescore_strict_oracle.py \
  --rows data/holdout/rows.jsonl --out data/strict_oracle_sensitivity.json
../../.venv/bin/python study2_report_metrics.py \
  --rows data/holdout/rows.jsonl \
  --unanswerable-rows data/holdout_unanswerable/rows.jsonl \
  --out data/report_metrics.json
```

### Primary results (n=150)

| Arm | Oracle ok (lenient) | Shipped k/n | False-release **lenient** k/n (all) | False-release **lenient** k/n (shipped) | False-release **strict** k/n (shipped) | ESCALATE k/n | Mean CPU s | Mean tokens |
|-----|----------------------|-------------|-------------------------------------|----------------------------------------|----------------------------------------|--------------|------------|-------------|
| **ONE (greedy draft\*)** | **73/150** | 74†/150 | 1/150 | 1/74 (1.4%) | **61/74 (82.4%)**†† | 76/150 | 8.40‡ / 16.94§ | 619‡ / 1262§ |
| MAJ3 | 60/150 | 62/150 | 2/150 | 2/62 (3.2%) | **51/62 (82.3%)** | 88/150 | 32.63 | 1875 |
| SELF_REFINE | 73/150 | 74/150 | 1/150 | 1/74 (1.4%) | **64/74 (86.5%)** | 76/150 | 23.79 | 1541 |
| VACANT | 73/150 | 74/150 | 1/150 | 1/74 (1.4%) | **61/74 (82.4%)** | 76/150 | 16.94 | 1262 |

\*ONE lenient oracle from **VACANT call-1** (`draft_oracle_success`); ONE **ungated** would ship **74/150** if contract-pass only (`exploratory_one_costs.json`). †ONE shipped = VACANT shipped (all repair attempts **ESCALATE**; **`final` equals greedy draft**). ††ONE strict FR = same shipped finals as VACANT (**61/74** strict rescore). ‡**EXPLORATORY** call-1-only mean CPU ~**8.40 s**, ~**619** tokens. §Full VACANT arm mean (includes no-op repair scheduling). **Strict** FR = `checks_study2_strict.oracle_whole` on shipped finals (0-CPU rescore).

**McNemar (exact, two-sided):**

| Contrast | (a) both ok | (b) A fail, B ok | (c) A ok, B fail | (d) both fail | p | n |
|----------|------------|------------------|------------------|---------------|---|---|
| **VACANT vs MAJ3 (primary)** | 43 | 17 | **30** | 60 | 0.079 | 150 |
| VACANT vs SELF_REFINE | 69 | 4 | 4 | 73 | 1.0 | 150 |

*(Shipped-correct lenient oracle; **a**/**d** = concordant pairs.)*

**Interpretation:** Point estimate favors VACANT (+8.7 pp oracle), discordant **c=30** vs **b=17** — **not** significant. **Not an accountability result**: weak **MAJ3** (sampling merge) vs **greedy-1**; any directional read is **greedy-vs-sampling**, not targeted repair.

### What repair did (and did not do)

| Mechanism | Value |
|-----------|--------|
| Repair fired | **76/150** |
| `final=={}` among repair-fired | **76/76** (truncation/clobber → **ESCALATE**) |
| Right→wrong (draft oracle ok → final oracle fail) | **0** |
| Final oracle vs ONE+gate proxy | **150/150** identical success bit |
| ONE+gate McNemar (final vs no-repair proxy) | b=0, c=0, p=1.0 |

**Conclusion:** The repair path **never improved** oracle over greedy draft; implementation failures dominate. **Repair efficacy was not tested.**

### Lenient vs strict oracle (shipped rows only; scripted categories)

| Category (`study2_report_metrics.py`) | MAJ3 | SELF_REFINE | VACANT |
|---------------------------------------|------|-------------|--------|
| both_pass (strict) | 11 | 10 | 13 |
| strict_line_items_field | 33 | 41 | 39 |
| strict_numeric_string | 14 | 18 | 16 |
| strict_vendor_string | 2 | 4 | 5 |
| lenient_fail among shipped | 2 | 1 | 1 |

**Strict rates (all n=150):** MAJ3 **11/150** (7.3%), SELF_REFINE **10/150** (6.7%), VACANT **13/150** (8.7%) — see `strict_oracle_sensitivity.json`.

### Unanswerable holdout (exploratory, n=20)

Both **MAJ3** and **VACANT**: **20/20 ESCALATE**, **0/20 shipped** — shared gate **withholds** on undecidable inputs (no false ship). Source: `report_metrics.json` → `unanswerable_exploratory`.

### Post-hoc ablation (Study 2)

**RESAMPLE3 vs VACANT_FIXED (n=40):** **skipped** (supervisor 07:05).

### Protocol deviations (Study 2)

See `STUDY2_DEVIATIONS.md`.

---

## Study 3 — Fixed repair mini-test (seed 271, fresh n=120)

**Freeze:** `272a54489` @ **08:06 Asia/Taipei** (`round2/study3/data/FREEZE_SHA256.json`). **Complete** before **10:45** stop: **120/120** triplets, **360** arm-rows (09:31 Taipei). Reporting clarifications: `CLARIFICATIONS_REPORTING_20261129.md` (**no harness change**).

### Judgment / scope

| Item | Disclosure |
|------|------------|
| **Scope** | Answerable synthetic `s3_hold_*` only (generator seed **271**, disjoint from Study 2) |
| **Independent contract test** | **None** — same in-repo `eval_clauses` / oracles as Study 2 |
| **ESCALATE owner** | Human reviewer role in prereg (`owner_escalate`); harness sets `escalated=True` only |
| **GATE_ONLY** | Descriptive **zero-repair** baseline (1 call) |
| **Dev prompts** | Single frozen `repair_prompts.py`; **no post-freeze per-arm prompt edits** |

### Arm parity (frozen `harness_study3.py` `6273390e9d842ff89dfdaff2c9cd9f8e314a01254825719a455722c6bbf551cb`)

| Arm | Spec | Realized (n=120) |
|-----|------|------------------|
| **VACANT_FIXED** | 1 greedy + ≤2 repairs, **T=0.2**, clause+evidence patch, `max_new_tokens=400`, parse fail → keep draft | **mean calls 1.83**, **1499** tokens, **49** repair→ESCALATE, **11** call1 parse fails |
| **RESAMPLE_PATCH** | 1 greedy + ≤2 resamples, **T=0.7**, no clause text, same merge/re-gate | **mean calls 1.82**, **1146** tokens, **40** repair→ESCALATE, **16** call1 parse fails |
| **GATE_ONLY** | 1 call | **mean calls 1.0**, **614** tokens |

**Primary label:** **CONFOUNDED** — shared `max_extra` and cap, but **different repair temperature and prompts**; realized tokens **not equal** (VACANT **+31%** vs RESAMPLE).

### Primary cohort (failed-gate drafts)

**n=62** tasks with call-1 contract fail (`draft_gate_pass=false` on VACANT_FIXED). **MDE (prereg):** ~**12–15 pp** at this n.

**Shipped-correct McNemar (VACANT_FIXED vs RESAMPLE_PATCH):**

| Oracle | (a) both ok | (b) V fail, R ok | (c) V ok, R fail | (d) both fail | p (exact) | Direction |
|--------|------------|------------------|------------------|---------------|-----------|-----------|
| **Lenient** | 1 | 9 | 1 | 51 | **0.021** | **Favors RESAMPLE** (not VACANT) |
| **Strict** | 0 | 0 | 0 | 62 | **1.0** | Tie |

**Falsifier 1 (VACANT beats RESAMPLE on shipped-correct, both oracles):** **FAILED** — no directional win under **both**; lenient discordant favors **RESAMPLE**. **Not** a significant **VACANT lift** (direction ≠ VACANT).

### False-release — lenient vs strict (shipped rows)

| Arm | **Lenient** FR shipped k/n [95% CI] | **Strict** FR shipped k/n (no CI; exploratory rescore) |
|-----|--------------------------------------|------------------------------------------------------|
| VACANT_FIXED | 2/60 [0.9%, **11.4%**] | **51/60 (85.0%)** |
| RESAMPLE_PATCH | 3/64 [1.6%, **12.9%**] | **55/64 (85.9%)** |
| GATE_ONLY | 2/56 [1.0%, **12.1%**] | **47/56 (83.9%)** |

**Falsifier 2 (prereg; lenient oracle only):** report **per-arm** shipped rates above — **not** a single pooled rate with independent-rows CI. Prereg bookkeeping: **5/124** pooled = **4.0%** (paired tasks; **do not** treat as i.i.d.). **Upper bounds ~11–13%** on lenient shipped FR **do not** rule out **>5%** population rate. **Highlight:** RESAMPLE **repaired-then-shipped** lenient FR **2/11** [5.1%, **47.7%**]; VACANT repaired-only **0/2** [0%, 65.8%] (n too small to compare).

### EXPLORATORY — call-1 divergence & full n=120 (post-hoc)

**Why “identical greedy” call-1 differs across arms (56 / 58 / 53 gate pass; 11 vs 16 parse-fail proxy):** each arm runs a **separate** `generate()` on the same task text (harness loops arms independently) — **no shared frozen call-1 draft**. Residual spread is separate decoding traces plus arm-specific empty-parse handling (GATE_ONLY coerces missing JSON to `{}`).

Source: `study3_exploratory_full.py` → `data/exploratory_full_n120.json`.

| Arm | shipped | lenient OK/shipped | strict OK/shipped | ESCALATE | lenient FR/shipped | strict FR/shipped | mean calls | mean tokens | mean CPU s |
|-----|---------|-------------------|-------------------|----------|-------------------|-------------------|------------|-------------|------------|
| GATE_ONLY | 56 | 54 | 9 | 64 | 2 | 47 | 1.00 | 614 | 8.76 |
| VACANT_FIXED | 60 | 58 | 9 | 60 | 2 | 51 | 1.83 | 1499.5 | 16.92 |
| RESAMPLE_PATCH | 64 | 61 | 9 | 56 | 3 | 55 | 1.82 | 1146 | 14.60 |

**McNemar shipped-correct, full n=120 (exploratory):**

| Oracle | (a) both ok | (b) V fail R ok | (c) V ok R fail | (d) both fail | p |
|--------|------------|-----------------|-----------------|---------------|---|
| Lenient | 51 | 10 | 7 | 52 | 0.629 |
| Strict | 8 | 1 | 1 | 110 | 1.0 |

Per-arm **strict OK/shipped** = **9** each (`exploratory_full_n120.json`); paired McNemar **(a)=8** concordant strict wins on the **same** tasks (**V ok** = **a+c** = **9**, **R ok** = **a+b** = **9**).

**Intersection cohort** (both arms call-1 gate fail on same task): **n=59**. Lenient **a=1,b=6,c=1,d=51,p=0.125** (**NS**); strict **a=0,b=0,c=0,d=59,p=1.0**. *(Prereg primary lenient **p=0.021** favors RESAMPLE; intersection exploratory caveats conditioning.)*

### Censoring / execution

- **Order:** bank task order; per task **GATE_ONLY → VACANT_FIXED → RESAMPLE_PATCH**
- **Stop:** generation finished **09:31 Taipei** (before **10:45** hard stop); **0** incomplete triplets
- **Replay:** `study3_finalize_report.py` → `data/study3_report.json` (`ca635e52…`)

```bash
cd research/trust-delivery-lift/round2/study3
./run_study3.sh   # completed run
../../.venv/bin/python study3_finalize_report.py \
  --rows data/run/rows.jsonl --bank data/tasks_study3.json \
  --out data/study3_report.json
```

**Headline (Study 3):** With **implemented** patch repair, **VACANT_FIXED does not beat RESAMPLE_PATCH** on the **prereg primary** failed-gate cohort (lenient discordant favors resample, **p=0.021**; exploratory both-call-1-fail **n=59**, **p=0.125 NS**). **Lenient** false-release per arm remains low pointwise but **CIs do not** exclude **>5%**. **Not** evidence that clause-targeted repair beats blind resample at 0.5B under a **CONFOUNDED** shared-cap design (**RESAMPLE repaired-only 2/11** lenient FR vs **0/2** VACANT).

---

## Appendix A — Filing online (exploratory only)

See prior filing appendix. **Not** headline evidence for invoice Study 2.

---

## Appendix B — Contract metrics (9b offline, leaky stub)

Filing consensus used **in-repo scripted profiles** — report **~48%** agreement with primary executor; not external validation.

---

## Synthesis

**Study 1–2:** Repair efficacy **not tested** (Study 2: broken repair path). **Study 3:** Working patch repair **ran**, but **VACANT_FIXED did not beat** **RESAMPLE_PATCH** on the prereg failed-gate cohort (shared **call cap**, **CONFOUNDED** T/prompt/tokens; lenient McNemar favors resample **p=0.021**; exploratory both-call-1-fail intersection **p=0.125 NS**). Across studies, **frozen gating** limits **lenient-oracle** false-release among shipped (**~1–3%** point estimates) while **strict-oracle** false-release among shipped rows is **~82–87%** (Study 2: **51/62–64/74** MAJ3–SELF_REFINE) and **~84–86%** (Study 3: **47/56–55/64** GATE–RESAMPLE) — contract PASS ≠ whole-invoice string oracle. That pattern **does not establish** accountability lift at **0.5B** on synthetic invoice tasks.

*(Removed unverified external n=44 decoding probe from headline narrative; not reproduced in this repository.)*

---

## 重現 (Study 1)

```bash
cd research/trust-delivery-lift/round2
../../.venv/bin/python recompute_fenced.py
```

`CRITIQUE_LOG.md` · Study 2 artifacts under `round2/study2/data/`.