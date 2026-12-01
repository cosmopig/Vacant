# P-LLM repairer analysis summary
- dataset: `dev`
- batch_invalid: `False`
- groups in run / paired / excluded: 78 / 78 / 0
- point estimate (P-LLM − L): -0.41025641025641024
- diff counts: `{"-1.0": 26, "-2.0": 3, "0.0": 49}`
- permutation: `{"method": "two-sided group-level sign-flip permutation; inclusive ties; Monte Carlo plus-one correction", "observed_mean": -0.41025641025641024, "p": 9.999000099990002e-05, "replicates": 10000, "seed": 20261130}`
- bootstrap 95%: `{"lower": -0.5384615384615384, "method": "group-level nonparametric percentile bootstrap; linear interpolation", "replicates": 2000, "seed": 20261129, "upper": -0.28205128205128205}`
- executable candidates: 220/390
- adopted groups: 73/78 non-void
- row-lock failed reports: 0/156
- repair/damage account: `{"B_to_C": 10, "B_to_W": 0, "C_to_W_or_D": 0, "W_to_C": 44}`
- correct flagged lines changed wrong: 0/20
Development-set output is tuning evidence only; it is not confirmatory evidence.
