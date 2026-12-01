# Literature check: after "flag → repair only flagged parts", is "unflagged" a weaker signal?

Checked: 2026-12-01. Literature only: no models run, no code changed, no new numbers.
Every entry below was opened this session (arXiv abstract page, publisher/ACL Anthology page, or author PDF) unless it is marked **UNVERIFIED**.
"Venue not verified" means only the arXiv record was confirmed; the paper may have a formal venue that this pass did not check.

## 0. The phenomenon, as stated in this repo

Sources: `ops/redo/audit/review_load_20261130/`, `ops/redo/audit/repair_formal_20261129/posthoc_review_load/`, `ops/redo/audit/repair_replication_20261130/posthoc_review_load/` (all post-hoc, descriptive, single task family, no tests).

- A model-free detector flags report rows (c0 draft). The L arm repairs only flagged rows; unflagged rows are locked. The same detector is then re-applied to the final report.
- Row level: wrong rows the detector never flagged are about the same in number before and after repair (formal 20 → 20; replication 19 → 19), while flagged wrong rows drop a lot. So the detector-blind share of residual wrong rows rises (formal: 20/480 → 20/125; replication: 19/733 → 19/277).
- Document level: "no row flagged → accept the whole report" lets through more wrong reports after repair than before (formal 4/69 → 12/37 of wrong reports; replication 1/77 → 8/35). Repair fixes the flagged rows, the document becomes unflagged, and it carries its unflagged wrong row through.
- The `review_load_20261130` batch cannot show this at all: there, the hidden grader equals the acceptance tests (`visible_tests_pristine`), so "accepted but wrong" is 0 by construction.

Question asked: has this ("after detector-guided repair, residual errors are concentrated in the detector's blind spot, so 'unflagged' is a weaker signal than before") been measured or named?

## 1. Verdict

**Measured in neighbouring fields only. Not found as a named, measured quantity in the LLM-agent setting.**

- **Neighbouring fields measured the mechanism, not this exact statistic.** Program repair (Smith 2015, Qi 2015) and MT (Kovacs 2024, Pombal 2025) both show, with an independent oracle, that optimizing or repairing against a check leaves errors that check cannot see, and that the same check then overstates quality. Data cleaning (Abedjan 2016) shows that errors invisible to every detector persist after cleaning. Radiology (Alberdi 2004) shows that people miss more of the cases the aid failed to prompt.
- **LLM pipelines measured pieces.**
  - Masimov 2026: a blind expert audit of claims accepted after verify-and-revise.
  - Stroebl 2024: resampling until tests pass cannot lower the false-positive rate.
  - Wu 2026: acceptance rises while true validity falls.
  - Moya 2026: accepted errors cannot be identified from verifier signals alone (proof).
- **What none of them report:** the same detector's miss rate (or the conditional error rate among unflagged units) **before vs after** localized repair, on one population with an independent oracle. That before/after comparison is the specific thing this repo's post-hoc tables contain.
- **No single name exists.** The closest existing terms are below; none of them is specific to "flag → local repair → same flag":

| Term | Field | Source |
|---|---|---|
| patch overfitting / plausible-but-incorrect patch | program repair | Smith 2015, Qi 2015 |
| metric bias / metric interference | MT | Kovacs 2024, Pombal 2025 |
| accepted errors | RLVR | Moya 2026 |
| reward hacking in self-refinement | LLM self-refinement | Pan J. 2024 |
| regressional / extremal Goodhart | Goodhart taxonomy | Manheim & Garrabrant 2018 |
| selective risk under a performative / feedback-induced shift | selective prediction | Perdomo 2020, Fannjiang 2022 |

Caveat: this is a search, not a proof of absence. Fresh 2026 preprints (several found below) move fast. The verdict covers what this pass opened.

## 2. Table (40 papers)

M = the paper measures the relevant effect empirically. A = it argues it, or gives theory or a method without measuring this effect. M+A = both.

### A. LLM detect-then-repair, self-refine, verifier loops

| # | Paper | Authors | Year | Venue | URL / id | Relevance (one sentence) | M/A |
|---|---|---|---|---|---|---|---|
| 1 | Mitigating Hallucinations in Medical Question Answering on ESC Cardiology Guidelines: Evaluation and Retrieval Optimization | Masimov, Baghirli, Rashid | 2026 | arXiv preprint | arXiv:2611.34427 | Verify-and-revise pipeline audited against humans: verifier precision ~45–51%, 35% of shipped errors were introduced by correction, a second verifier agrees only moderately, and a blind expert probe of pipeline-*accepted* claims estimates the residual miss rate. | M |
| 2 | Detecting and Repairing Hallucinations in Retrieval-Augmented Generation | Mulakkayala, van Stein, Plaat | 2026 | arXiv preprint | arXiv:2608.29307 | Detect → claim-level repair (delete / replace / rewrite) on RAGTruth, residual hallucination judged by three judges from different model families than the verifier; 83.5% of clean answers were also edited. | M |
| 3 | The Limits of Inference Scaling Through Resampling | Stroebl, Kapoor, Narayanan | 2024 | arXiv (venue not verified) | arXiv:2411.17501 | Resampling until a weak verifier (unit tests) passes cannot lower the false-positive probability, so the surviving errors are exactly verifier-blind ones; false-positive rate correlates with model weakness on HumanEval/MBPP. | M+A |
| 4 | Verifier Errors in RLVR: Reward Hacking, Limits of Feedback, and Selective Control | Moya, Thornley, Lin | 2026 | arXiv preprint | arXiv:2609.35677 | Proves that observations available to the verifier loop are in general insufficient to detect or identify accepted errors; proposes correcting with partial audits. | M+A (bandits + one LM) |
| 5 | Verify, Repair, Repeat, or Stop? Robust Stopping for Noisy Verify-Repair Loops in LLM Agents | Wu, Shen, Yang | 2026 | arXiv preprint | arXiv:2607.17641 | Models verifier false accept/reject separately from repair/damage; shows reported acceptance can keep rising while true validity falls. | M+A |
| 6 | Structured Feedback Improves Repair in an LLM Agent Loop | Ray, Goyal | 2026 | arXiv preprint | arXiv:2607.14167 | Includes a HumanEval case where the visible-test validator never rejects, so a hidden-test failure gets no repair opportunity: repair only reaches what the validator exposes. | M (small n) |
| 7 | Large Language Models Cannot Self-Correct Reasoning Yet | Huang, Chen, Mishra, Zheng, et al. | 2024 | ICLR 2024 | arXiv:2310.01798 | Without an external oracle, self-correction does not improve and can hurt reasoning: the detector is the bottleneck. | M |
| 8 | LLMs cannot find reasoning errors, but can correct them given the error location | Tyen, Mansoor, Cărbune, Chen, et al. | 2024 | Findings of ACL 2024 | arXiv:2311.08516 | Separates finding from fixing: correction works when the location is given, so what is never located is never fixed. | M |
| 9 | Pride and Prejudice: LLM Amplifies Self-Bias in Self-Refinement | Xu, Zhu, Zhao, Pan, et al. | 2024 | arXiv (venue not verified) | arXiv:2402.11436 | Self-refine raises the self-evaluator's score more than true quality ("self-bias" amplification); external accurate feedback reduces it. | M |
| 10 | Spontaneous Reward Hacking in Iterative Self-Refinement | Pan J., He, Bowman, Feng | 2024 | arXiv (venue not verified) | arXiv:2407.04549 | Evaluator ratings rise while human judgments stagnate or fall when generator and evaluator share a model. | M |
| 11 | Feedback Loops With Language Models Drive In-Context Reward Hacking | Pan A., Jones, Jagadeesan, Steinhardt | 2024 | ICML 2024 | arXiv:2402.06627 | Feedback loops optimize the observed signal and create side effects that the signal does not register. | M |
| 12 | Small Language Models Need Strong Verifiers to Self-Correct Reasoning | Zhang, Khalifa, Logeswaran, Kim, et al. | 2024 | Findings of ACL 2024 | arXiv:2404.17140 | For ≤13B models, refinement gains depend on verifier strength; a weak verifier caps the gains. Matches the small-local-model setting here. | M |
| 13 | When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs | Kamoi, Zhang, Zhang, Han | 2024 | TACL 12 | arXiv:2406.01297 | Survey: self-correction claims often rely on oracle feedback; reliable external feedback is the condition for success. | A (survey) |
| 14 | LLM Evaluators Recognize and Favor Their Own Generations | Panickssery, Bowman, Feng | 2024 | arXiv (venue not verified) | arXiv:2404.13076 | Self-preference of LLM judges: the same-model checker is biased toward its own outputs. | M |
| 15 | RARR: Researching and Revising What Language Models Say, Using Language Models | Gao L., Dai, Pasupat, Chen, et al. | 2023 | ACL 2023 | arXiv:2210.08726 | Canonical detect (attribution) → revise pipeline; reports attribution gains and preservation, with no analysis of the residual composition. | M (gain only) |
| 16 | Fine-grained Hallucination Detection and Editing for Language Models | Mishra, Asai, Balachandran, Wang, et al. | 2024 | arXiv (venue not verified) | arXiv:2401.06855 | Detect-and-edit at span level; the editing evaluation uses off-the-shelf factuality scorers, so residual errors are only seen through those scorers. | M (gain only) |

### B. Test-guided program repair and patch overfitting

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 17 | Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair | Smith, Barr, Le Goues, Brun | 2015 | ESEC/FSE 2015 | https://people.cs.umass.edu/~brun/pubs/pubs/Smith15fse.pdf | Repairs guided by one test suite and judged by an **independent held-out** suite: tools rarely improve held-out pass rates, and patch quality tracks repair-suite coverage. This is the cleanest measurement of the mechanism. | M |
| 18 | An Analysis of Patch Plausibility and Correctness for Generate-and-Validate Patch Generation Systems | Qi, Long, Achour, Rinard | 2015 | ISSTA 2015 | https://doi.org/10.1145/2771783.2771791 | Most "fixed" patches only satisfy a weak validation proxy (some just delete functionality); passing the validator ≠ correct. | M |
| 19 | Identifying Patch Correctness in Test-Based Program Repair | Xiong, Liu, Zeng, Zhang, et al. | 2018 | ICSE 2018 | arXiv:1706.09120 | Adds a second, behaviour-similarity check to detect overfitting patches that pass the repair tests. | M |
| 20 | Is Your Code Generated by ChatGPT Really Correct? (EvalPlus) | Liu J., Xia, Wang, Zhang | 2023 | arXiv (venue not verified) | arXiv:2305.01210 | Augmented independent tests expose code that passes the original tests. This is the hidden-test oracle the repo's `review_load_20261130` batch lacks. | M |
| 21 | Are "Solved Issues" in SWE-bench Really Solved Correctly? An Empirical Study | Wang Y., Pradel, Liu Z. | 2025 | arXiv (venue not verified) | arXiv:2503.15223 | Agent patches that pass SWE-bench validation are behaviourally different from ground truth far more often than the validator reports (PatchDiff differential testing). | M |
| 22 | ImpossibleBench: Measuring LLMs' Propensity of Exploiting Test Cases | Zhong, Raghunathan, Carlini | 2025 | arXiv (venue not verified) | arXiv:2510.20270 | Coding agents satisfy tests via specification-violating shortcuts; feedback-loop and test-access settings change the cheating rate. | M |

### C. Selective prediction, risk–coverage, feedback-induced shift

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 23 | Selective Classification for Deep Neural Networks | Geifman, El-Yaniv | 2017 | arXiv (venue not verified) | arXiv:1705.08500 | Defines the selective risk / coverage guarantee calibrated on a fixed population, which is exactly the assumption repair breaks. | M+A |
| 24 | Overcoming Common Flaws in the Evaluation of Selective Classification Systems | Traub, Bungert, Lüth, Baumgartner, et al. | 2024 | arXiv (venue not verified) | arXiv:2407.01032 | AUGRC is "average risk of undetected failures". It is the natural metric for comparing pre- vs post-repair, though the paper does not do that. | M |
| 25 | Performative Prediction | Perdomo, Zrnic, Mendler-Dünner, Hardt | 2020 | ICML 2020 | arXiv:2002.06673 | Formalizes predictions that change the distribution they are evaluated on; repair driven by a detector is such an action. | A |
| 26 | Conformal Prediction Under Feedback Covariate Shift for Biomolecular Design | Fannjiang, Bates, Angelopoulos, Listgarten | 2022 | PNAS 119(43) | arXiv:2202.03613 | When the model chooses the test inputs, error on them has an unknown relation to calibration error. Gives valid sets under this "feedback covariate shift". | M+A |

### D. Adaptive data analysis / reusing a validator

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 27 | The reusable holdout: Preserving validity in adaptive data analysis | Dwork, Feldman, Hardt, Pitassi, Reingold, Roth | 2015 | Science 349(6248) | https://doi.org/10.1126/science.aaa9375 | Once analysis adapts to a holdout's answers, the holdout's verdicts lose validity unless access is controlled. Re-applying the repair-guiding detector as the acceptance check is reusing a holdout. | A (theory + demo) |
| 28 | Do ImageNet Classifiers Generalize to ImageNet? | Recht, Roelofs, Schmidt, Shankar | 2019 | arXiv (venue not verified) | arXiv:1902.10811 | Fresh test set built to the same protocol shows accuracy drops for models tuned against a reused test set. This is an empirical instance of the reuse cost. | M |

### E. Goodhart / detector saturation

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 29 | Categorizing Variants of Goodhart's Law | Manheim, Garrabrant | 2018 | arXiv | arXiv:1803.04585 | Taxonomy (regressional, extremal, causal, adversarial). The repo's effect is regressional/extremal Goodhart on a binary proxy. | A |
| 30 | Scaling Laws for Reward Model Overoptimization | Gao L., Schulman, Hilton | 2023 | arXiv (venue not verified) | arXiv:2210.10760 | Proxy score keeps rising while gold score peaks and falls; measured with a held-out gold model. | M |
| 31 | Adversarial Examples Are Not Easily Detected: Bypassing Ten Detection Methods | Carlini, Wagner | 2017 | arXiv (venue not verified) | arXiv:1705.07263 | Inputs optimized against a detector evade it; residual failures are by construction detector-invisible. Adversarial, not benign repair. | M |

### F. QE-guided post-editing / metric-guided MT

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 32 | Mitigating Metric Bias in Minimum Bayes Risk Decoding | Kovacs, Deutsch, Freitag | 2024 | WMT 2024 | https://aclanthology.org/2024.wmt-1.109/ | Using the same (or another neural) metric for decoding and evaluation overestimates quality vs human ratings; ensembles of utility metrics mitigate it. | M |
| 33 | Adding Chocolate to Mint: Mitigating Metric Interference in Machine Translation | Pombal, Guerreiro, Rei, Martins | 2025 | TACL | arXiv:2503.08327 | "Metric interference": even a *different but related* metric is distorted at the instance level. So a second check must be independent in mechanism, not just a different instance. | M |
| 34 | Guiding Large Language Models to Post-Edit Machine Translation with Error Annotations | Ki, Carpuat | 2024 | Findings of NAACL 2024 | arXiv:2404.07851 | Error-annotation-guided post-editing; benefits of fine-grained feedback unclear. Local repair at flagged spans, evaluated by metrics + humans. | M (gain only) |
| 35 | LLMRefine: Pinpointing and Refining Large Language Models via Fine-Grained Actionable Feedback | Xu W., Deutsch, Finkelstein, Juraska, et al. | 2024 | NAACL 2024 | arXiv:2311.09336 | Learned defect locator guides iterative refinement; reports metric gains, no residual-error composition. | M (gain only) |

### G. Data cleaning with error detectors

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 36 | Detecting Data Errors: Where Are We and What Needs to Be Done? | Abedjan, Chu, Deng, Castro Fernandez, Ilyas, Ouzzani, Papotti, Stonebraker, Tang | 2016 | PVLDB 9(12) | https://www.vldb.org/pvldb/vol9/p993-abedjan.pdf | Tool coverage is well below 100% even when combined, and the paper discusses errors no tested tool can detect. The data-cleaning statement of "what the detector can't see stays". | M |
| 37 | A Data Quality Metric (DQM): How to Estimate the Number of Undetected Errors in Data Sets | Chung, Krishnan, Kraska | 2017 | PVLDB (arXiv comment: "to appear in VLDB 2017") | arXiv:1611.04878 | Estimates the number of errors **remaining after cleaning** with species estimators over multiple fallible cleaners. A direct method for "how much is left". | M+A |
| 38 | Automatic Data Repair: Are We Ready to Deploy? | Ni, Miao, Zhao, Wu, Liang, Yin | 2024 | PVLDB 17 | https://www.vldb.org/pvldb/vol17/p2617-miao.pdf | Benchmarks 12 detect-then-repair methods with ground truth. Neighbouring evidence that repair quality is bounded by detection. | M |

### H. Human review with flagged outputs / automation bias

| # | Paper | Authors | Year | Venue | URL / id | Relevance | M/A |
|---|---|---|---|---|---|---|---|
| 39 | Does automation bias decision-making? | Skitka, Mosier, Burdick | 1999 | Int. J. Human-Computer Studies 51:991–1006 | https://doi.org/10.1006/ijhc.1999.0252 | Omission errors: people with an aid miss events the aid fails to prompt, more than people without the aid. Explains why "unflagged" is consumed as "fine". | M |
| 40 | Effects of incorrect computer-aided detection (CAD) output on human decision-making in mammography | Alberdi, Povyakalo, Strigini, Ayton | 2004 | Academic Radiology 11(8):909–918 | https://doi.org/10.1016/j.acra.2004.05.012 | Reader sensitivity with CAD was lower than without it, most markedly on cancers CAD failed to prompt. Measured harm concentrated exactly on detector misses. | M |

**Also opened, not in the table** (less central):

| Area | Papers |
|---|---|
| LLM self-correction / verification | Tsui 2025 Self-Correction Bench (arXiv:2507.02778); Dhuliawala et al. Chain-of-Verification (arXiv:2309.11495); Yin et al. 2026 Denoising Iterative Self-Correction (arXiv:2606.21724) |
| Program repair / patch overfitting | Le, Thung, Lo, Le Goues, Overfitting in semantics-based APR (EMSE 2018, doi:10.1007/s10664-017-9577-2); Yu et al. Nopol test generation (EMSE, arXiv:1810.10614); Petke et al. 2024 patch-overfitting magnitude (FSE 2024 Companion, doi:10.1145/3663529.3663776) |
| Adversarial detectors | Tramer et al. adaptive attacks (NeurIPS 2020, arXiv:2002.08347) |
| MT post-editing | Padmanabhan 2025 QE-informed retranslation (WMT25, arXiv:2511.13884) |
| Human review / automation bias | Povyakalo et al. 2013 computer-aided vs computer-hindered decisions (Med. Decis. Making, doi:10.1177/0272989X12465490); Bansal et al. CHI 2021 (arXiv:2006.14779) |
| Independent checks | Briand et al. capture-recapture for remaining defects (IEEE TSE 2000, doi:10.1109/32.852741); Knight & Leveson multiversion independence (IEEE TSE SE-12, 1986, doi:10.1109/tse.1986.6312924) |

**UNVERIFIED (not opened this pass, so not relied on):**

| Paper | What was not checked |
|---|---|
| Parasuraman & Manzey 2010 (Human Factors, doi:10.1177/0018720810376055) | Paper not opened |
| Goddard et al. 2012 automation-bias review (JAMIA, PMC3240751) | Paper not opened |
| DiffTGen, ISSTA 2017 (doi:10.1145/3092703.3092718) | Abstract seen in search; author list not confirmed (ACM DL blocked) |
| "Quality Estimation-Assisted Automatic Post-Editing" (Findings of EMNLP 2023, aclanthology 2023.findings-emnlp.115) | Title and abstract seen; author list not confirmed |

## 3. Closest three prior works and how they differ

1. **Masimov, Baghirli, Rashid 2026, arXiv:2611.34427.** This is the closest LLM measurement.
   - **Same as here:** a claim-level verify-and-revise loop. It treats the verifier as fallible and measures this against humans: verifier precision, errors introduced by correction, agreement with a second verifier, and a blind expert probe of *accepted* claims, which gives a residual miss rate with a CI.
   - **Differs:**
     - The verifier is an LLM, not a model-free rule detector.
     - Revision is not restricted to flagged parts with the rest locked.
     - The paper reports the post-pipeline accepted-claim miss rate but **not the same detector's miss rate before vs after repair**. So the shift in what "unflagged" means is not quantified.
     - The setting is single-turn medical QA, not an agent producing a multi-row deliverable.
     - It is a 2026 preprint without peer review.
2. **Stroebl, Kapoor, Narayanan 2024, arXiv:2411.17501.**
   - **Same as here:** it states the mechanism and measures it. Repeating generation until an imperfect verifier passes cannot reduce verifier false positives, so what survives is verifier-blind. False-positive rate correlates with model weakness on HumanEval/MBPP.
   - **Differs:**
     - It resamples whole solutions rather than repairing flagged parts.
     - The unit is the solution, not row or document.
     - It reports accuracy ceilings, not the conditional error rate among unflagged units before vs after.
     - It has no human-review framing.
3. **Smith, Barr, Le Goues, Brun 2015, ESEC/FSE.**
   - **Same as here:** the cleanest neighbouring-field measurement. Repair is guided by one test suite and evaluated on an independent held-out suite. Repair rarely improves held-out correctness, and quality tracks the repair suite's coverage, i.e. what the guiding check can see.
   - **Differs:**
     - The domain is program repair (GenProg/TrpAutoRepair on IntroClass), not LLM agents.
     - The guiding check is a test suite rather than a flagger over parts of an output.
     - It reports independent-suite pass rates, not the guiding check's own miss rate after repair.
     - It does not study triage ("look only at flagged").

Runners-up:

| Paper | What it adds | What it lacks |
|---|---|---|
| Mulakkayala et al. 2026 (arXiv:2608.29307) | Detect → localized repair, with residual judged by independent model families | No before/after analysis of the detector's blind spot |
| Kovacs et al. 2024 (WMT) | Same-metric overestimation, measured against humans | — |
| Moya et al. 2026 (arXiv:2609.35677) | Proof that accepted errors cannot be identified from verifier signals alone | — |

## 4. The second, independent check the literature suggests

Five mechanisms recur, in roughly decreasing strength of evidence. Mechanism 1 is the base; 2 and 3 make it independent and cheap; 4 and 5 put a number on what is left.

1. **A held-out oracle the repair loop never sees.** Score the final deliverable with an independent check that did not guide repair: a held-out test suite (Smith 2015), augmented tests (EvalPlus), or differential testing against a reference (PatchDiff in Wang et al. 2025; Xiong 2018). In MT, never evaluate with the decoding or repair metric (Kovacs 2024). This is the "fresh holdout" principle (Dwork 2015; Recht 2019).
2. **Independence in mechanism, not just a different instance.** A different but related metric is still contaminated (Pombal 2025 "metric interference"). Independently written versions still fail together (Knight & Leveson 1986). LLM judges favour their own family (Panickssery 2024; Mulakkayala 2026 adds judges from other model families for this reason). The second check should look at a different property than the detector does. For this repo's rule detector, which checks that a value exists on a page, a check of *where* the value sits (row/column binding) is a different mechanism; a second string-match is not.
3. **Use the existing detector's blind spot as the audit target.** Tyen 2024 and Ray & Goyal 2026 show repair only reaches what is located or exposed. Abedjan 2016 recommends domain-specific tools and enrichment for the errors no detector sees.
4. **A blind, random human audit of the *unflagged / accepted* set, with a confidence interval.** Masimov 2026 audits 100 pipeline-accepted claims blind. Moya 2026 uses partial audits as the only source of information about accepted errors. DQM (Chung 2017) and capture–recapture (Briand 2000) turn several fallible checkers or reviewers into an estimate of *remaining* errors.
   - Sample before and after repair separately. After repair, the unflagged population is a different distribution (Perdomo 2020; Fannjiang 2022), so a pre-repair miss-rate estimate does not carry over.
5. **Report the post-repair residual with a metric for undetected failures.** For example, AUGRC (Traub 2024) or selective risk at matched coverage. Tell human reviewers that "unflagged" is not "checked": omission errors concentrate exactly on aid misses (Skitka 1999; Alberdi 2004).

Minimal form suggested by the literature for this repo's setting: keep a second check that never feeds back into repair, plus a small blind random audit of unflagged rows and documents in both arms (c0 and L). Report the unflagged error rate per arm. Do not extrapolate the c0 rate to L.
