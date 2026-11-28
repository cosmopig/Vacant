#!/usr/bin/env bash
# Run only when primary holdout has 450 rows.
set -euo pipefail
cd "$(dirname "$0")"
N=$(wc -l < data/holdout/rows.jsonl)
if [[ "$N" -lt 450 ]]; then
  echo "Primary incomplete: $N/450 — refusing ablation."
  exit 2
fi
exec /agent/repos/Vacant/.venv/bin/python exploratory_ablation/harness_ablation.py "$@"