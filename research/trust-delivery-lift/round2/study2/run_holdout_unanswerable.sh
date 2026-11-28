#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export TOKENIZERS_PARALLELISM=false
exec /agent/repos/Vacant/.venv/bin/python harness_study2.py \
  --split holdout_unanswerable_ids \
  --arms MAJ3,VACANT \
  --out data/holdout_unanswerable