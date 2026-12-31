#!/usr/bin/env bash
# Full comparison campaign: every fixture x RUNS, thinking on then off, then a summary.
# Usage: evaluations/run_campaign.sh [runs=10]
# Unattended; ~40-50 min at 10 runs. Keep games/video off the GPU while it runs.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
RUNS="${1:-10}"
LOG="$REPO/evaluations/results/campaign_$(date +%Y%m%d_%H%M%S).log"
mkdir -p "$(dirname "$LOG")"

"$REPO/evaluations/verify_fixtures.sh"           # refuse to run on broken fixtures
echo "Campaign: $RUNS runs/task, thinking medium then off. Log: $LOG"

{
  "$REPO/evaluations/run_agent_eval.sh" medium "$RUNS"
  "$REPO/evaluations/run_agent_eval.sh" off "$RUNS"
} 2>&1 | tee "$LOG"

echo
echo "Done. Re-summarize anytime: evaluations/summarize_agent_eval.py evaluations/results/suite_*"
