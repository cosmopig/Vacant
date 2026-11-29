# Repair pilot materials validity audit — 2026-11-29

This package is value-free: it contains no article titles, answer values, candidate values, private paths, or source URLs. The source domain used by the fetcher was `en.wikipedia.org` through the MediaWiki API path `/w/api.php` only.

## Frozen inputs

- Exclusion list: 327 titles from 6 source manifests; SHA-256 `c050dbb235b72805e6ee4762f03d72e407bdc5fd795e9aba9726c333d4a2f4fb`.
- Pilot manifest SHA-256 `b5926fb3e45cbe9eec33cac259bdce37895007d5f5cf5ba9e9ba13eb7c0922f8`; cycle-0 `t0` `2026-11-29T01:10:00Z`; selection seed `20261129`.
- Class distribution: A=4, B=4, C=4 sets (target 4/4/4).
- Pages/claims: A 12/60, B 12/60, C 12/60.
- Final build-pass client counters: 27 uncached network requests, 301 cache hits (earlier candidate-scan responses were reused from the private cache).

## Validity gate

- Zero overlap with exclusion list: `True`.
- Incidental-text hits in answer keys: 0.
- Relocation errors: 0; missing API provenance entries: 0.
- Synthetic controls: 0 failed; false accepts 0, false rejects 0.
- Manual calibration sample sizes (correct/non-correct buckets): A 40/40, B 40/40, C 40/40.
- Class A: false-reject 0.0 (upper95 0.07215752450551455); false-accept 0.0 (upper95 0.07215752450551455).
- Class B: false-reject 0.0 (upper95 0.07215752450551455); false-accept 0.0 (upper95 0.07215752450551455).
- Class C: false-reject 0.0 (upper95 0.07215752450551455); false-accept 0.0 (upper95 0.07215752450551455).
- Fields over 5% and marked unused: [].
- Parse errors counted separately, not treated as wrong: 61 in all calibration rows; sampled parse-error rows A 20, B 1, C 0; excluded from semantic controls 61.

## Result

**Validity check passed: `True`.**

Calibration method: no agent output existed. Must-pass rows were legal rewrites (format, scale expansion, date rendering, case, separators, or set order); must-fail rows were wrong scale/currency/sign/order/missing-element/unit/period/date perturbations. Human labels are therefore assigned by construction before scoring, and the private row-level value sample is stored only in the private materials directory.

Machine-readable details: `build_summary.json`, `exclusion_summary.json`, `field_pattern_table.json`, `synthetic_controls.json`, `manual_review_rows.json`, `manual_review_summary.json`, `validity_summary.json`, `program_hashes.json`.
