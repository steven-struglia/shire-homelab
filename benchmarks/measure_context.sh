#!/usr/bin/env bash
# Experiment B: what does a bigger context window cost?
#   Part 1: VRAM at several configured context sizes (llama-server load logs + nvidia-smi)
#   Part 2: generation speed with 0/32k/64k/128k tokens already in context (llama-bench -d)
# Usage: benchmarks/measure_context.sh [model.gguf]   (router must be stopped; ~5-10 min)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BIN="${LLAMA_BIN:-$HOME/src/llama.cpp/build/bin}"
MODEL="${1:-$HOME/models/bartowski/Qwen_Qwen3.5-9B-GGUF/Qwen_Qwen3.5-9B-Q5_K_M.gguf}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="$REPO/benchmarks/results/raw/context_$STAMP"
PORT=9940

# The router itself may stay up; what matters is that no model is resident in VRAM.
KEY_FILE="$HOME/.config/homelab/llama-api-key"
if curl -fsS 127.0.0.1:9931/health >/dev/null 2>&1; then
  loaded=$(curl -fsS 127.0.0.1:9931/models -H "Authorization: Bearer $(tr -d '\n' < "$KEY_FILE")" |
    python3 -c 'import json,sys; print(" ".join(m["id"] for m in json.load(sys.stdin)["data"] if m["status"]["value"] != "unloaded"))')
  if [[ -n "$loaded" ]]; then
    echo "Router has model(s) loaded: $loaded. Unload in Pi with /llama (or stop the router)." >&2; exit 1
  fi
  echo "Router is up with no model loaded: OK."
elif pgrep -x llama-server >/dev/null; then
  echo "A standalone llama-server is running; stop it first." >&2; exit 1
fi
mkdir -p "$OUT"
baseline=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
echo "baseline VRAM used (desktop etc.): ${baseline} MiB"

echo
echo "== Part 1: VRAM vs configured context"
printf '%-8s %-10s %-12s %-12s %-14s %-12s\n' ctx weights_MiB KV_MiB compute_MiB smi_used_MiB model_MiB
for ctx in 32768 65536 131072 196608; do
  log="$OUT/server_ctx$ctx.log"
  "$BIN/llama-server" -m "$MODEL" --host 127.0.0.1 --port $PORT -c $ctx -np 1 -ngl all -fa on --jinja -lv 4 > "$log" 2>&1 &
  pid=$!
  for _ in $(seq 120); do
    curl -fsS 127.0.0.1:$PORT/health >/dev/null 2>&1 && break
    kill -0 $pid 2>/dev/null || break
    sleep 0.5
  done
  if curl -fsS 127.0.0.1:$PORT/health >/dev/null 2>&1; then
    used=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
    w=$(grep -oP 'CUDA0 model buffer size =\s*\K[0-9.]+' "$log" | head -1)
    kv=$(grep -oP 'CUDA0 KV buffer size =\s*\K[0-9.]+' "$log" | head -1)
    cb=$(grep -oP 'CUDA0 compute buffer size =\s*\K[0-9.]+' "$log" | tail -1)
    printf '%-8s %-10s %-12s %-12s %-14s %-12s\n' $ctx "$w" "$kv" "$cb" "$used" "$((used - baseline))"
  else
    printf '%-8s FAILED TO LOAD (see %s)\n' $ctx "$log"
  fi
  kill $pid 2>/dev/null || true; wait $pid 2>/dev/null || true
  sleep 2
done | tee "$OUT/vram.txt"

echo
echo "== Part 2: generation speed vs tokens already in context (tg128, 3 reps)"
echo "   (depth 131072 needs a ~130k-token prefill first; this part takes a few minutes)"
"$BIN/llama-bench" -m "$MODEL" -ngl 99 -fa on -p 0 -n 128 -d 0,32768,65536,131072 -r 3 -o jsonl > "$OUT/tg_depth.jsonl"
python3 "$REPO/benchmarks/summarize_llama_bench.py" "$OUT/tg_depth.jsonl" | tee "$OUT/tg_depth.txt"
echo
echo "Saved to $OUT"
