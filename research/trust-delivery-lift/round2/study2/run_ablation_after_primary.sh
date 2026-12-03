#!/usr/bin/env bash
# Run only when primary holdout has 450 rows.
set -euo pipefail
cd "$(dirname "$0")"
if pgrep -f 'holdout_answerable_ids.*data/holdout' >/dev/null 2>&1; then
  echo "Primary writer still running — refusing ablation."
  exit 2
fi
N=$(wc -l < data/holdout/rows.jsonl)
echo "Primary stopped at arm_rows=$N (ablation n=40 post-hoc)."
exec /agent/repos/Vacant/.venv/bin/python exploratory_ablation/harness_ablation.py "$@"