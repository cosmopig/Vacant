# P-LLM repairer analysis summary
- dataset: `confirm`
- batch_invalid: `False`
- groups in run / paired / excluded: 80 / 80 / 0
- point estimate (P-LLM − L): -0.5
- diff counts: `{"-1.0": 27, "-2.0": 7, "0.0": 45, "1.0": 1}`
- permutation: `{"method": "two-sided group-level sign-flip permutation; inclusive ties; Monte Carlo plus-one correction", "observed_mean": -0.5, "p": 9.999000099990002e-05, "replicates": 10000, "seed": 20261130}`
- bootstrap 95%: `{"lower": -0.65, "method": "group-level nonparametric percentile bootstrap; linear interpolation", "replicates": 2000, "seed": 20261129, "upper": -0.3625}`
- executable candidates: 38/80
- adopted groups: 2/80 non-void
- row-lock failed reports: 0/160
- repair/damage account: `{"B_to_C": 0, "B_to_W": 0, "C_to_W_or_D": 0, "W_to_C": 18}`
- correct flagged lines changed wrong: 0/0
**模型自寫程式的修復不如逐行重寫**
