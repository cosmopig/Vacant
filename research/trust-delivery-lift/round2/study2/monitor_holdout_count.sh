#!/usr/bin/env bash
# Count-only monitor (no row peek). Safe to cron while primary runs.
set -euo pipefail
cd "$(dirname "$0")"
ROWS=data/holdout/rows.jsonl
N=0
[[ -f "$ROWS" ]] && N=$(wc -l < "$ROWS")
TS=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
printf '%s arm_rows=%s\n' "$TS" "$N" > data/holdout/ROW_COUNT.txt
printf '%s\n' "$N"