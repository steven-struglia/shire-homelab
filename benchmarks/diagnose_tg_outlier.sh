#!/usr/bin/env bash
# Diagnose the occasional ~4x slow tg repetition seen in llama-bench.
#
# Hypotheses:
#   H1 periodic Windows/driver event or clock/power drop -> visible in telemetry,
#      lands wherever the clock happens to be, not on a fixed repetition index
#   H2 llama-bench / CUDA graph behaviour -> fixed repetition index, disappears
#      with GGML_CUDA_DISABLE_GRAPHS=1, telemetry looks normal
#
# Runs tg128 x10 twice (CUDA graphs on, then off) while sampling nvidia-smi
# every 100 ms, then aligns each repetition with the telemetry.
# Usage: benchmarks/diagnose_tg_outlier.sh   (router must be stopped; keep the desktop idle)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="${LLAMA_BIN:-$HOME/src/llama.cpp/build/bin}/llama-bench"
MODEL="${1:-$HOME/models/bartowski/Qwen_Qwen3.5-9B-GGUF/Qwen_Qwen3.5-9B-Q5_K_M.gguf}"
OUT="$REPO/benchmarks/results/raw/outlier_$(date +%Y%m%d_%H%M%S)"
FIELDS=timestamp,pstate,clocks.sm,clocks.mem,power.draw,utilization.gpu,temperature.gpu,clocks_event_reasons.active

if pgrep -x llama >/dev/null || pgrep -x llama-server >/dev/null; then
  echo "A llama server is running; stop it first (pkill -x llama)." >&2
  exit 1
fi
mkdir -p "$OUT"

run() {  # $1 = label, remaining = env assignments
  local label=$1; shift
  echo "[$label] tg128 x10 with telemetry..."
  nvidia-smi --query-gpu=$FIELDS --format=csv,noheader,nounits -lms 100 > "$OUT/$label.gpu.csv" &
  local mon=$!
  sleep 1  # idle baseline
  env "$@" "$BENCH" -m "$MODEL" -ngl 99 -fa on -p 0 -n 128 -r 10 -o jsonl > "$OUT/$label.jsonl"
  date '+%Y/%m/%d %H:%M:%S.%N' > "$OUT/$label.end"
  sleep 1
  kill "$mon"; wait "$mon" 2>/dev/null || true
}

run graphs_on  DUMMY=1
run graphs_off GGML_CUDA_DISABLE_GRAPHS=1

python3 "$REPO/benchmarks/analyze_tg_outlier.py" "$OUT"
