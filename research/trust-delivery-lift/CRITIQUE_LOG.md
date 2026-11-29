# CRITIQUE_LOG — `research/trust-delivery-lift`

Record of external (Gemini) critiques and responses.

**Timezone:** Rows through 2026-11-28 ~13:35 are **UTC** (VM). Rows marked **~21:xx** were mis-labeled UTC — they are **Asia/Taipei** local on commit day (≈ UTC+8).

| Time | Critique | Response |
|------------|----------|----------|
| 2026-11-28 13:20 | *(awaiting first relay)* | Initial push: typed scorer + synthetic controls; equal 2-call arms; pilot v1 complete. Documented known design gap (non-paired call1 per arm) before v2 fix. |
| 2026-11-28 13:35 | *(self-review / expected)* Speed over scale; 0.5B only | Confirmed no 7–9B; Colab notebook uses 0.5B CPU path only. |
| 2026-11-28 13:35 | *(self-review)* Pairing & visible grader | v2 `freeze_drafts.py`, visible currency/city/source-digit checks; confirmatory held-out null. |
| 2026-11-28 21:23 Asia/Taipei | **Gemini** (upload `ideas-20261128-2123`): (1) n=12 no power—need n≥120–200; (2) 8% Pass@1 floor—not accountability; (3) separate visible vs oracle 2×2; no credit for abstention; (4) 0.5B in-context editing paralysis—use harness merge not full JSON rewrite; (5) BLIND weak baseline—use Maj@3/logprob Bo3 matched CPU+tokens | **Pilot 1 kept as honest null.** Round 2: `PREREG_ROUND2.md`, invoice 8-field bank, field-locked VACANT + STITCH, Maj3/LPB3 baselines, n≥150 holdout, gating secondary Rank 4. |
| 2026-11-28 17:30 Asia/Taipei | **User + GAP_MAP** (`GAP_MAP_94bb.md`, `LINKS_5e63.md`): P0 typed extraction controls; round-2 primary = field-lock + **BLIND** as key baseline (Maj/BoN not contribution); Filing-Evidence offline typed audit + stop rule; binding avoid list §4; milestone ~06:00 Taipei = P0 + one real result | **Done:** `validate_controls.py` → 15/15 controls; **Filing offline** on HF qwen3.5-9b C1: catch **74.3%** on quote-pass-wrong (n=101), false reject **4.8%** (n=724), stop rule **pass** → online filing arms allowed. `PREREG_ROUND2.md` rewritten. Maj3 demoted to non-contribution baseline in prereg. |

### PRE-RUN self-critique (standing rule) — contract / zero-discretion reframe — 2026-11-28 ~21:37 UTC

**Strongest objection (owner):** Renaming “typed check” to “contract” still hides **requester judgment** (which clauses exist, tolerances, when to ESCALATE). If those choices are made **after** seeing false rejects, accountability is theater and trust does not transfer.

**Confounds:** (1) Filing **primary** contract still reads `gold.unit/scale/period` from `questions.jsonl`—benchmark answer-key fields, not a separately authored legal doc. (2) **Independent** compiler was not yet truly blind (could leak gold). (3) `frozen_at=now()` mutates hashes across runs. (4) “100% reproducibility” is same-process replay, not a hostile third party with only contract bytes. (5) Evidence page stub ≠ full filing HTML—provenance clause may be **incomplete by construction**, making false rejects look like “incompleteness” without fixing delivery.

**Judgment-laden / post-hoc risk:** Tolerances `0.001 / 0.5`, multi-column ESCALATE threshold `>2`, and which ops are in scope were tuned on qwen3.5-9b C1 offline curves—**forbidden** unless frozen before that audit and never changed after.

**What would falsify the reframe:** (a) **Independent vs primary** delivery decisions agree &lt;90% on held tasks → lift is not contract-stable. (b) **False-release rate** among contract `PASS` deliveries is high vs oracle → gates do not reduce wrong shipment. (c) **ESCALATE** rate ~0 while humans would dispute definitions → semantic gap still decided silently somewhere. (d) After freezing, **changing only** `distinct_numbers_escalate_above` moves false-reject/catch materially → still discretionary tuning.

**Survival conditions (proceed only if enforced):** Freeze opcode set + tolerances in `round2/contract/PREREG_CONTRACT.md` **before** any new metrics; hash **excludes** timestamps; `freeze_contracts.py` writes bytes **before** online harness reads them; independent author uses **question string + form only** (no `gold` JSON); report **35 false rejects** as **documented incompleteness** (no clause narrowing post hoc); third-party check = **re-run `executor.py` on frozen contract files** (agreement must be 100%); online small-model results labeled **separate** from 9b checker validity.

**Verdict:** **Proceed** with implementation under the survival conditions above; **do not** claim “zero judgment” globally—claim **judgment relocation** to requester + named `owner_escalate`, executor fixed.

| 2026-11-28 ~21:38 UTC | **Owner** (standing rule): critique before contract experiment | **Logged above.** Code changes: frozen hashes, independent blind compiler, `PREREG_CONTRACT.md`, metrics + REPORT “Where judgment lives”. |
| 2026-11-28 ~21:40 UTC | **Self-falsification (contract metrics on qwen C1)** | Independent vs primary same delivery decision **47.9%** (≪90% survival rule) → **cannot** claim delivery lift is stable across blind contract authors; primary **ESCALATE 0%** (multi-column disputes not surfaced on primary profile). False-release among contract PASS **3.6%** (26/721). Re-run agreement **100%**. Report as **judgment relocation evidence + contract-author sensitivity**, not “solved trust.” |

### PRE-RUN — consensus contract + CPU subset — 2026-11-28 ~21:45 UTC

**Objection:** “Consensus” can smuggle judgment if authors are not truly blind or if we pick the threshold ≥2 **after** seeing 52% disagreement.

**Confounds:** (1) Only **three** scripted authors—not human requesters. (2) Consensus measured on **opcode sets**, but param drift (tolerance) might still differ. (3) Subset **random seed** chosen after seeing slow run—must fix seed **before** restarting harness. (4) Killing dev tmux mid-write could corrupt rows—checkpoint append-only OK.

**Post-hoc risk:** Dropping clauses that hurt catch rate on qwen9b—**forbidden**; consensus rule is structural only.

**Falsifier:** Under consensus, **catch on quote-pass-wrong** falls below primary catch by **>10 pp** OR **false-release** rises **>2 pp** → consensus “lift story” dead—report plain null.

**Survival:** `PREREG_CONSENSUS_CONTRACT.md` + seed **42** + three author IDs frozen **now**; metrics on qwen C1 only before small-model arms complete.

**Verdict:** Proceed.

### PRE-RUN — overnight CPU filing subset — 2026-11-28 ~21:46 UTC

**Objection:** Shrinking n to finish = power failure; Colab fallback = different stack.

**Falsifier:** If 0.5B filing zero-wrong rate CI overlaps all arms → no mechanism story anyway.

**Survival:** Pre-registered **220 questions / 20 filings** (`subset_prereg_seed42.json`); same arms; label subset on every row.

**Verdict:** Proceed; kill competing dev harness.

### PRE-RUN — uncontested vs contested split — 2026-11-28 ~13:55 UTC

**Objection (owner + self):** Consensus blocking **524/724** correct rows is a **non-shippable “refuse everything” gate**; **100% catch** on wrong rows is **trivial** when almost nothing PASSes. **521** `multi_column_escalate` disagreements dominate — not proof of smart gating.

**Confound:** Uncontested region defined by **three scripted authors**, not human panels. “Auto-decided” may be tiny coverage.

**Post-hoc risk:** Picking coincident-primary-consensus to rescue shipping **after** seeing block rate — **forbidden**.

**Falsifier:** On **uncontested-only** auto-PASS, false-release **≥ primary false-release** OR coverage **&lt;5%** → “honest coverage” claim fails.

**Verdict:** Pre-register `PREREG_COVERAGE_SPLIT.md` **now**; metrics on qwen9b first, then small-model arms **without** changing thresholds.

| 2026-11-28 ~13:55 UTC | **Consensus refuse gate critique** | Logged above; split analysis prereg + script before reading 0.5B filing outcomes beyond interim counts.

| 2026-11-28 21:50 Asia/Taipei | **Consensus contract metrics (post-prereg)** | **Opcode agree 3/3:** provenance, value_in_span. **2/3:** multi_column_escalate, scale, unit — **521** primary PASS → consensus ESCALATE. **Param split:** status_found_fields on **all** tasks (different required field lists). Consensus catch **100%** vs primary **74%** on quote-pass-wrong but **524/724** correct rows blocked vs **36** (**35→36** after contract-backed executor). False-release PASS: primary **3.6%**, consensus **0%**. **Lift under consensus ≠ shippable lift** — honesty trade, not falsifier triggered on catch drop. |

### PRE-RUN — Supervisor VAC-1 (2026-11-28 22:05 Asia/Taipei) — before acting

**Objection:** Pivoting CPU to holdout after peeking at 0.5B filing interim is post-hoc; adding MAJ3 now could be tuned to beat BLIND; relabeling Filing without re-run is cheap exit.

**Confounds:** 2 holdout rows already exist; Filing numbers still in git.

**Falsifier:** Holdout VACANT vs MAJ3 null with honest costs → no delivery lift claim.

**Survival:** Freeze `PREREG_HOLDOUT_ADDENDUM.md` + SHA256 **before** reading row 3+; stop filing; relabel Filing **leaky dev upper bound**; scripted “independent authors” labeled honestly.

**Verdict:** Act per ranked list.

| 2026-11-28 22:05 Asia/Taipei | **Supervisor VAC-1 (hourly)** | **(1)** Stop 0.5B filing (floor 0/6); **holdout first** BLIND/VACANT/**MAJ3**/**LPB3** n=150. **(2)** Equal-cost logging; McNemar VACANT vs MAJ3 frozen. **(3)** Filing = **leaky dev upper bound** (gold-evidence page stub). **(4)** 2×2 + U grid prereg; consensus needs coverage floor. **(5)** Timezone fix; scripted authors honest; 35→36 noted. |

### PRE-RUN — Supervisor VAC-1 (2026-11-28 23:00 Asia/Taipei) — visible checker pause

**Objection:** Resuming holdout before fixing checker repeats false V− on oracle-correct rows; any amendment after seeing 22-task interim risks tuning MAJ3/τ to interim discordance.

**Confounds:** Rows 0–87 run under `unknown_field` on `vendor`; VACANT **n_calls≈2** is mostly **early visible-all-fail** stopping micro-repair, not cross-arm draft cache (each arm calls `lm.generate` independently).

**Falsifier:** After `checks.py` fix, dev gold **170/170** visible+oracle pass — if holdout confirmatory still shows **100% V−**, checker still broken.

**Survival:** Fence **hold_000–hold_021** as `pilot_excluded`; hashed `PREREG_HOLDOUT_AMENDMENT_20261128.md` + `checks.py` SHA256; resume only `holdout_05b_confirmatory/` with `--exclude-ids`; no peeking until confirmatory complete; exploratory interim logged (BLIND/VACANT 14/22 oracle, MAJ3 13/22, 1 VACANT–MAJ3 discordant); dropped post-hoc cost non-inferiority.

**Verdict:** Fix checker on dev tests only; push amendment; resume confirmatory uninterrupted.

| 2026-11-28 23:00 Asia/Taipei | **Supervisor VAC-1 (hourly)** | **Pause holdout** — `vendor` → `unknown_field`; fence 22 tasks; amendment + cost/draft logging + gating secondary exploratory; no post-hoc Pareto claim. |

### PRE-RUN — overnight watch + recompute + 1.5B (2026-11-28 23:01 Asia/Taipei)

**Objection:** Polling tmux then running `recompute_r2.py` mid-flight breaks “no peek”; starting 1.5B before holdout gate wastes CPU; interim at 10:30 without fixed n invites threshold shopping on partial McNemar.

**Confounds:** Confirmatory may finish **after** 10:30 Taipei (~5 h at ~40 s/row); 1.5B filing same contract stack as stopped 0.5B — still not confirmatory delivery evidence.

**Falsifier:** If confirmatory completes with oracle rates flat vs BLIND → primary null stands even with full n.

**Survival:** Peek only **row counts** until 512 rows OR clock **≥11:30 Taipei** (interim stop **10:30** if rate projects miss); recompute **only** `holdout_05b_confirmatory/rows.jsonl`; 1.5B **after** holdout gate; REPORT labels exploratory gating + any partial confirmatory with **stopping reason**; no post-hoc Pareto.

**Verdict:** Proceed with count-only polling; batch analysis at gate.

| 2026-11-28 23:47 Asia/Taipei | **Owner** (push cadence) | Commit locally during long runs; **push ≤1 / ~3h** + final REPORT before 12:00 Taipei — reduce PR email noise. |

### PRE-RUN — Supervisor VAC-1 (2026-11-29 00:05 Asia/Taipei) — seal primary, no confirmatory peek

**Objection:** “170/170 dev” looped holdout gold; LPB3 τ ad hoc; `{}=={}` gating bias; cost parity asserted without distributions; Goodhart on VACANT visible gate unreported.

**Confounds:** Confirmatory harness still running — code fixes to gating affect **future rows only**; primary McNemar untouched.

**Falsifier:** Primary seal + dev-only tests pass without editing `checks.py` after holdout feedback.

**Survival:** Doc-only primary seal + manifest in confirmatory dir; restrict gold test to **dev_ids n=20** + specificity perturbations; cost/Goodhart on **pilot_excluded only**; quarantine LPB3 gate; disclose answerable-only scope; **no** confirmatory outcome reads this turn.

**Attestation:** `checks.py` logic unchanged in this patch (vendor fix from prior commit only); `test_visible_checker_dev.py` scope narrowed, not tuned on holdout.

**Verdict:** Act doc + gating guard + pilot audits; keep confirmatory run alive.

| 2026-11-29 00:05 Asia/Taipei | **Supervisor VAC-1 (hourly)** | Primary seal; dev 20/20 gold; cost pilot audit; gating quarantine; no restart. |

### POST-RUN — Confirmatory complete (2026-11-29 ~00:12 Asia/Taipei)

**Outcome:** 512/512 rows; primary McNemar VACANT vs MAJ3 **p=1.0** (1 discordant). **Verdict:** honest null — no lift claim.

**Exploratory gaps logged:** VACANT visible gate 25% oracle-fail among visible-pass; LPB3 gate invalidated; costs not parity.

| 2026-11-29 ~00:12 Asia/Taipei | **Confirmatory gate** | `recompute_r2.py` + `summary.json`; 1.5B filing started; REPORT primary section updated. |

### PRE-RUN — Failure anatomy + null wording (2026-11-29 ~00:17 Asia/Taipei)

**Objection:** Post-hoc clause mapping could smuggle holdout tuning; reframing null as “release safety win” without measured false-release on gated ship overstates.

**Confounds:** Visible checks ≠ filing contract clauses — invoice **field contracts** only; micro-repair cap 4 may truncate fixable errors.

**Falsifier:** If most oracle fails are **visible-pass**, Goodhart is dominant; if most **visible-fail unrepaired**, capacity story dominates.

**Survival:** Label **exploratory**; use frozen `visible_detail` / re-run checks on stored `final` only; report false-release **only** where visible gate would ship; no new checker edits; 1.5B poll count-only until 12:00 push.

**Verdict:** Proceed anatomy script + REPORT honesty; keep tmux filing alive.

| 2026-11-29 ~00:18 Asia/Taipei | **Failure anatomy (exploratory)** | 32/32 VACANT oracle fails had **visible pass**; all **`vendor`** vs gold; 0 visible-fail unrepaired; false-release if gated 25%. |

### PRE-RUN — Zombie holdout contamination (2026-11-29 01:00 Asia/Taipei) — **before confirmatory reads**

**Objection:** Prior agent read `summary.json` after gate; extending fence post hoc without killing writers is cosmetic.

**Confounds:** `3240dc4a` committed broken-checker rows **16:04Z** before primary seal **16:10Z**; dual harness + shared CPU; VACANT n_calls=1 may be greedy-pass not repair.

**Falsifier:** If untouched-only primary McNemar still null at reduced n → honest; if only “all 128” looked null, primary was confounded.

**Survival:** Kill **all** `harness_r2` → `holdout_05b` writers; freeze **task-ID list** in hashed addendum **from filesystem only**; primary = hold_(K+1)…end; secondary = hold_022…end labeled; disclose 3240dc4a; contention re-run rule frozen **before** opening confirmatory JSON.

**Verdict:** Kill processes, audit K, seal addendum, disclose — no restart of clean confirmatory rows.

| 2026-11-29 01:00 Asia/Taipei | **Supervisor VAC-1 URGENT** | Zombie `holdout_05b` run; extend fence; primary untouched IDs only. |

### PRE-RUN — Final REPORT bundle (2026-11-29 ~01:10 Asia/Taipei)

**Objection:** Comparing partial 0.5B (1188 rows) to full 1.5B overstates gate gains; box-side probe not in-repo → unverifiable.

**Survival:** Label **exploratory**; filing-clustered bootstrap from existing `recompute_filing`; note 0.5B incomplete stop; cite intervention probe as **external parallel** with numbers given in owner brief, not re-derived; invoice = greedy vs vote-3 + incomplete vendor clause.

**Verdict:** Run compare script; synthesis section; tight push.

| 2026-11-29 ~01:12 Asia/Taipei | **Final bundle** | Filing 05b/15b compare; synthesis + box-side probe cross-ref; invoice = incomplete contract not repair. |

### PRE-RUN — Study 2 + REPORT erratum (2026-11-29 02:00 Asia/Taipei)

**Objection:** Post-hoc Study 2 bank after v1 null is p-hacking unless prereg+SHA256 precede any holdout row; derived-field harness arm would fake repair.

**Confounds:** 860d2518 peek before fence; v1 vendor clause cannot show repair; filing gold page_text leaky.

**Falsifiers:** activation <15% → dormant mechanism; McNemar null → honest stop.

**Survival:** Erratum in REPORT; Study 2 generator+prereg commit before holdout JSONL; dev-only calibration 20–65% greedy window; no harness-computed totals; single writer; ESCALATE not ship on budget exhaust.

**Verdict:** REPORT ≤30m, then Study 2 pipeline.

| 2026-11-29 02:00 Asia/Taipei | **Supervisor VAC-1** | Erratum; invoice=coverage; filing appendix; Study 2 fresh prereg bank. |

### PRE-RUN — Study 2 code deviations (2026-11-29 03:00 Asia/Taipei)

**Objection:** Patching harness during live holdout or peeking partial McNemar invalidates primary; ablations must be labeled post-hoc.

**Confounds:** (1) Live PID already loaded frozen bytecode — disk edits for **secondary split** must not restart primary. (2) Strict-oracle rescore still **peeks** at partial finals — OK only in sensitivity appendix, not primary McNemar. (3) ONE+gate McNemar from VACANT rows is **paired within-row**, not a separate greedy arm run.

**Falsifiers:** RESAMPLE3 ≥ VACANT_FIXED post-hoc ⇒ repair story dead; unanswerable ESCALATE ~0 ⇒ shared gate fails on corrupt tasks.

**Survival:** Count-only tmux health; disclose a–d in REPORT; extend `recompute_study2.py` with `--complete` gate; unanswerable in separate `rows.jsonl`; ablation only after 450 rows; strict-oracle 0 CPU at end.

**Verdict:** Monitor writer; document confounds; no primary tampering/restart.

| 2026-11-29 03:00 Asia/Taipei | **Supervisor + Gemini** | VACANT wholesale replace / MAJ3 confound / SELF_REFINE 2-call / scorer 8a20fa5d; actions 1–4 ranked. |

### PRE-RUN — Throughput + blinding (2026-11-29 04:00 Asia/Taipei)

**Objection:** Dual harnesses + committing partial rows = slow primary and peek contamination before McNemar; missing n<150 plan invites post-hoc “effective.”

**Confounds:** Agent already read rows in `c71cf984e`; cannot un-see — seal at 04:00 and **attest blind thereafter**. Live harness bytecode ≠ on-disk harness hash (unanswerable split edit).

**Falsifiers:** n_tasks&lt;120 at 10:00 ⇒ report as **underpowered / stopped early**, not lift. Re-opening `rows.jsonl` during run ⇒ invalidate blind claim.

**Survival:** Kill unanswerable + block ablation parallel; `PREREG_STOPPING_20261129.md` + hashed `recompute --finalize`; gitignore primary rows; `ROW_COUNT.txt` only; REPORT placeholders by 04:30; unanswerable + ablation n=40 **after** primary stop.

**Verdict:** Protect single writer to 10:00 Taipei; analysis on complete triplets only.

| 2026-11-29 04:00 Asia/Taipei | **Supervisor + Gemini** | ~58 rows/h; pause secondary; stopping rule + blind counts; draft REPORT. |

### PRE-RUN — Stay active until REPORT (2026-11-29 05:00 Asia/Taipei)

**Objection:** Idling after 04:00 freeze lets holdout finish with no analysis agent watching.

**Survival:** 10–15 min count-only poll; at stop `--finalize` + strict rescore + REPORT fill (primary McNemar as prereg); push; unanswerable then n=40 ablation; **final REPORT push by 11:30 Taipei** even if secondaries incomplete.

**Verdict:** Sleep-loop monitor until stop; no peek until stop.

| 2026-11-29 05:00 Asia/Taipei | **Supervisor** | ~85/h observed → full bank ~07:30; hard REPORT deadline 11:30. |

**Incident (agent):** Wrong wall-clock epoch in poll loop killed primary at **188** arm-rows (~21:00Z). **Restarted** `study2-holdout` append-only; log as **stopping-rule deviation** unless bank completes before 10:00 Taipei. |

| 2026-11-29 06:02 Asia/Taipei | **Supervisor check-in** | Progress commit (counts only); tmux **alive** PID 186605; no parallel harness; **118/150 triplets** @ 354 arm-rows (~22:03Z). Continue poll → `--finalize` @ stop. |

| 2026-11-29 ~06:43 Asia/Taipei | **Primary stop** | **150/150 triplets**, 450 arm-rows; McNemar VACANT vs MAJ3 **p=0.079** (null); repair net 0 vs ONE+gate. |

### POST-STOP — Primary analysis (2026-11-29 ~06:43 Asia/Taipei)

**Verdict:** Pre-registered contrast **not significant**; **no “effective” / lift** wording. Headline = McNemar as prereg’d. Mechanism shows repair fires but does not move oracle vs draft on this implementation.

| 2026-11-29 07:05 Asia/Taipei | **Supervisor + Gemini (critique-20261129-0700)** | **SIGN ERROR** in 13a00464 REPORT: wrote c>b favors MAJ3; correct is **VACANT +13 discordant**, p=0.079 NS. Repair **not tested** (76/76 `{}`). Fix denominators, costs, judgment wording, drop unverified probe; unanswerable **20/20 ESCALATE**; skip ablation. |

| 2026-11-29 08:05 Asia/Taipei | **Supervisor VAC-1** | **ed8c2bb2/1e81d871** accepted: sign, repair untested, k/n, costs, unanswerable. **Study 3** authorized: fixed repair vs RESAMPLE_PATCH on fresh seed, freeze by **09:15 Taipei** else skip. |

| 2026-11-29 09:00 Asia/Taipei | **Supervisor + Gemini (0900)** | **272a5448** freeze on time. **No harness change.** Report arm parity from frozen SHA256; split falsifier direction vs p; per-arm false-release denominators; censoring; scope. |

### PRE-RUN — Final REPORT polish (2026-11-29 10:05 Asia/Taipei)

**Objection:** Primary cohort conditioning on VACANT call-1 while arms diverge at call-1 misread as shared draft; strict FR omitted → synthesis overclaims "1–4%".

**Survival:** No new runs; exploratory tables only; McNemar (a,b,c,d); lenient vs strict FR paired in prose; per-arm CI upper bounds honest.

**Verdict:** Post-hoc scripts on existing rows; push before 11:40.

| 2026-11-29 10:05 Asia/Taipei | **Supervisor + Gemini (08cd1035)** | Selection bias disclosure; strict FR; falsifier CI wording; McNemar labels. |

**Agent self-critique (10:05 polish):** Earlier REPORT tied Study 3 call-1 parity to a shared greedy draft — wrong given per-arm `generate()`. Synthesis quoted **~1–4%** false-release without **lenient-oracle** qualifier and without **strict** shipped rates (~**85%** in Study 3 exploratory). Falsifier 2 pooled **4.0%** was easy to misread as a tight CI; per-arm upper **~11–13%** must be explicit. **Fix:** `CRITIQUE_LOG` first, then REPORT + exploratory JSON only (no harness/prereg touch).

### FINAL text-only pass (2026-11-29 11:03 Asia/Taipei, base **99805012d**)

**Gemini:** zero-discretion OK; four internal inconsistencies. **Verified:** (1) ONE strict **0/74** in REPORT vs **61/74** on VACANT shipped finals (rescore); `exploratory_one_costs.json` used draft-only field. (2) per-arm strict OK **9/ship** matches rows; McNemar strict **a=8** not 9 (paired recount on `rows.jsonl`). (3) MAJ3 trail **8.7 pp** not 13 pp. (4) drop **equal-budget**; add exploratory intersection **p=0.125** caveat; strict FR bands **~82–87%** (S2) / **~84–86%** (S3).

**Verdict:** REPORT wording only; stop after push.

### PRE-RUN — Study 3 reporting only (2026-11-29 09:00 Asia/Taipei)

**Disclosure (pre-outcome):** Primary VACANT vs RESAMPLE share `max_extra=2` and `REPAIR_CAP=400` but differ **repair temperature (0.2 vs 0.7)** and **prompt content** (`6273390e…`); comparison may be **CONFOUNDED** if realized calls/tokens diverge. Falsifier 1 needs **both** oracles; 0–0 discordant = not a win. Falsifier 2 prereg **pooled** arms — also report **VACANT repaired-only** vs 5%. Stop **10:45 Taipei**; incomplete triplets excluded.

### PRE-RUN — Study 3 mini repair test (2026-11-29 08:05 Asia/Taipei)

**Objection:** Study 3 could smuggle dev tuning into holdout if prompts change after peek.

**Survival:** Prompts tuned on ≤10 dev only **before** prereg SHA256; new generator seed; ≤120 items; stop **10:45 Taipei**; McNemar on failed-draft cohort only; strict+lenient both reported.

**Verdict:** Freeze before any Study 3 row; skip if freeze late.

## Anticipated critic targets (pre-buttress)

1. **Non-paired drafts in pilot v1** — Fixed in v2: `freeze_drafts.py` + `harness.py --drafts`.
2. **Visible grader too weak (EVR starved)** — Added currency-required visible rule, hq_city comma rule, digit-in-source check (no gold).
3. **Scale / big models** — Scope locked to Qwen2.5-0.5B CPU only; Colab notebook deferred / 0.5B only.