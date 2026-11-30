# P-LLM repairer analysis summary
- dataset: `dev`
- batch_invalid: `False`
- groups in run / paired / excluded: 2 / 2 / 0
- point estimate (P-LLM − L): -0.5
- diff counts: `{"-1.0": 1, "0.0": 1}`
- permutation: `{"method": "two-sided group-level sign-flip permutation; inclusive ties; Monte Carlo plus-one correction", "observed_mean": -0.5, "p": 1.0, "replicates": 10000, "seed": 20261130}`
- bootstrap 95%: `{"lower": -1.0, "method": "group-level nonparametric percentile bootstrap; linear interpolation", "replicates": 2000, "seed": 20261129, "upper": 0.0}`
- executable candidates: 2/4
- adopted groups: 0/2 non-void
- row-lock failed reports: 0/4
- repair/damage account: `{"B_to_C": 0, "B_to_W": 0, "C_to_W_or_D": 0, "W_to_C": 0}`
- correct flagged lines changed wrong: 0/0
Development-set output is tuning evidence only; it is not confirmatory evidence.
