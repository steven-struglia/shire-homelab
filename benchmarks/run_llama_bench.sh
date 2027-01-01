#!/usr/bin/env bash
# Engine-level baseline with llama-bench. Raw JSONL goes to benchmarks/results/raw/.
# Usage: benchmarks/run_llama_bench.sh [model.gguf]
# Stop the router first (pkill -x llama) so the GPU is not shared.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="${LLAMA_BIN:-$HOME/src/llama.cpp/build/bin}/llama-bench"
MODEL="${1:-$HOME/models/bartowski/Qwen_Qwen3.5-9B-GGUF/Qwen_Qwen3.5-9B-Q5_K_M.gguf}"
OUT="$REPO/benchmarks/results/raw"
STAMP="$(date +%Y%m%d_%H%M%S)"
COMMON=(-m "$MODEL" -ngl 99 -fa on -r 5 -o jsonl)

mkdir -p "$OUT"
if pgrep -x llama >/dev/null || pgrep -x llama-server >/dev/null; then
  echo "A llama server is running; stop it first (pkill -x llama)." >&2
  exit 1
fi

echo "GPU memory in use before run: $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)"

echo "[1/2] prefill at 512/2048/8192 tokens + 128-token generation..."
"$BENCH" "${COMMON[@]}" -p 512,2048,8192 -n 128 > "$OUT/bench_pp_tg_$STAMP.jsonl"

echo "[2/2] generation with 0/4096/12288 tokens already in context..."
"$BENCH" "${COMMON[@]}" -p 0 -n 128 -d 0,4096,12288 > "$OUT/bench_depth_$STAMP.jsonl"

ls -l "$OUT"/*_"$STAMP".jsonl
