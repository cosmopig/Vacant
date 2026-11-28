# trust-delivery-lift 結果報告

**分支：** `research/trust-delivery-lift`  
**模型：** Qwen2.5-0.5B-Instruct CPU（invoice Study 1 & 2）；filing 見附錄  
**截止目標：** 2026-11-29 12:00 Asia/Taipei（Study 2 primary 修訂版 **2026-11-29 ~07:30 Asia/Taipei**）

## English abstract (headline)

**Study 1 (invoice v1):** **Repair was not tested** (**0%** `n_calls>1`, **0%** ESCALATE). Measured **contract coverage** on a check-blind spec: **25%** silent false-release among visible-pass deliveries (**32/128** shipped-with-visible-pass rows in sensitivity slice; all oracle gaps on **`vendor`**). Pre-registered McNemar **VACANT vs MAJ3**: **b=0, c=1, p=1.0** (fenced **n=54** and sensitivity **n=128**); **b** = VACANT fail & MAJ3 ok, **c** = VACANT ok & MAJ3 fail → one discordant pair favoring VACANT, **not significant**. **Not** a delivery-accuracy lift.

**Study 2 (n=150 answerable, full triplets):** **Repair was not tested** — **76/76** repair firings end with **`final=={}`** (truncation/clobber) and **ESCALATE**; **`oracle_whole(final)` equals greedy draft (ONE) outcome on **150/150** tasks (`one_plus_gate_oracle_match_final_k=150`). Pre-registered McNemar **VACANT vs MAJ3**: oracle rates **73/150 vs 60/150** (+8.7 pp); **b=17, c=30, p=0.079** (**NS** at α=0.05). **b** = VACANT fail & MAJ3 ok; **c** = VACANT ok & MAJ3 fail → discordant pairs **favor VACANT** (30−17=13 = 73−60), but **cannot claim accountability**: MAJ3 is a **weak baseline** (3× T=0.7 string merge, **trails greedy-1 by 13 pp**). What was measured: **greedy-1 + frozen clause gate** → **1/150** unconditional false-release (**1/74** among shipped = **1.4%**), **76/150 ESCALATE** (on answerable tasks, ESCALATE = **withhold**, not oracle failure).

**Filing / consensus (Study 1 context):** in-repo **scripted** alternate clause profiles — **not** external requesters. **No independent contract compiler for Study 2.**

---

## Audit-trail erratum (peek ordering)

| Event | SHA | UTC | What happened |
|-------|-----|-----|----------------|
| Full confirmatory summary committed | **`860d2518c`** | **~16:14Z** | `summary.json` + REPORT claiming **n=128** primary null |
| Fence addendum + `summary_fenced.json` | **`3f9ba8733`** | **~16:57Z** | **K=95**; primary **n=54** |
| Study 2 primary analysis | **`13a00464d`** | **~22:43Z** | 150 triplets; REPORT erratum **07:05 Taipei** fixes McNemar sign prose |

**Study 1 McNemar (both slices):** **b=0** (VACANT fail, MAJ3 ok), **c=1** (VACANT ok, MAJ3 fail), **p=1.0** — no significant contrast.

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
| **Primary McNemar VACANT vs MAJ3** | **n=54:** b=0,c=1,p=1.0 · **n=128 exploratory:** b=0,c=1,p=1.0 |
| **False-release (visible pass → oracle fail)** | **~25%** among visible-pass shipped (vendor clause) |

Artifacts: `summary_fenced.json`, `PREREG_HOLDOUT_FENCE_ADDENDUM_20261129.md`.

---

## Study 2 — Invoice reconciliation

**Primary stop:** 2026-11-28T22:43Z, **150/150** complete triplets, **450** arm-rows. Stopping rule: `PREREG_STOPPING_20261129.md`.

### Reproducibility (full SHA256)

| Artifact | SHA256 |
|----------|--------|
| `checks_study2.py` | `67129c53f3d3647c65d5912df05512061b56e81649d80939f702ae7cbaadffba` |
| `harness_study2.py` (on-disk; live run bytecode may differ) | `fd3535aa9b8203254f61f1b190848356d3b0c0ded67c637361a2d585b195f810` |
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

| Arm | Oracle ok (lenient) | Shipped k/n | False-release **k/n (all)** | False-release **k/n (shipped only)** | ESCALATE k/n | Mean CPU s | Mean tokens |
|-----|----------------------|-------------|----------------------------|--------------------------------------|--------------|------------|-------------|
| **ONE (greedy draft\*)** | **73/150** | 74†/150 | 1/150 | 1/74 | 76/150 | 16.94‡ | 1262‡ |
| MAJ3 | 60/150 | 62/150 | 2/150 | 2/62 | 88/150 | 32.63 | 1875 |
| SELF_REFINE | 73/150 | 74/150 | 1/150 | 1/74 | 76/150 | 23.79 | 1541 |
| VACANT | 73/150 | 74/150 | 1/150 | 1/74 | 76/150 | 16.94 | 1262 |

\*ONE statistics taken from **VACANT rows** (`draft_oracle_success` / shared greedy call1). †ONE shipped = VACANT shipped. ‡VACANT arm costs (includes no-op repair calls).

**McNemar (exact, two-sided):**

| Contrast | b (A fail, B ok) | c (A ok, B fail) | p | n |
|----------|------------------|------------------|---|---|
| **VACANT vs MAJ3 (primary)** | 17 | **30** | 0.079 | 150 |
| VACANT vs SELF_REFINE | 4 | 4 | 1.0 | 150 |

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

### Post-hoc ablation

**RESAMPLE3 vs VACANT_FIXED (n=40):** **skipped** (supervisor 07:05; not finished by 10:30).

### Protocol deviations

See `STUDY2_DEVIATIONS.md` (VACANT/MAJ3 implementation, scorer, writer restart @188 rows).

---

## Appendix A — Filing online (exploratory only)

See prior filing appendix. **Not** headline evidence for invoice Study 2.

---

## Appendix B — Contract metrics (9b offline, leaky stub)

Filing consensus used **in-repo scripted profiles** — report **~48%** agreement with primary executor; not external validation.

---

## Synthesis

**Neither study tested repair under a working repair path.** Study 1 lacked activation; Study 2’s repair calls **always** collapsed to `{}`. Both runs support **frozen clause gating** diagnostics (false-release rates, ESCALATE) and **honest nulls** on weak baselines — **not** proof that clause-targeted accountability improves delivery at 0.5B.

*(Removed unverified external n=44 decoding probe from headline narrative; not reproduced in this repository.)*

---

## 重現 (Study 1)

```bash
cd research/trust-delivery-lift/round2
../../.venv/bin/python recompute_fenced.py
```

`CRITIQUE_LOG.md` · Study 2 artifacts under `round2/study2/data/`.