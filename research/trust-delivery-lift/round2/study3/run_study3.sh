#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export TOKENIZERS_PARALLELISM=false
exec /agent/repos/Vacant/.venv/bin/python harness_study3.py \
  --split study3_holdout_ids \
  --arms GATE_ONLY,VACANT_FIXED,RESAMPLE_PATCH \
  --out data/run