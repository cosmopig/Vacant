#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if pgrep -f 'holdout_answerable_ids.*data/holdout' >/dev/null 2>&1; then
  echo "Primary still running — refusing unanswerable holdout."
  exit 2
fi
exec ./run_holdout_unanswerable.sh