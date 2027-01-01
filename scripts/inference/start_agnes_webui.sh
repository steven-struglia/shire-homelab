#!/usr/bin/env bash
# Start Agnes-3.1-Flash (IQ4_XS) on :9932 as a drop-in local backend for homelab-router.
# Keeps the 11.3 GB per_layer_token_embd lookup table in system RAM and offloads
# N_CPU_MOE MoE layers to CPU so the rest + KV cache fits in RTX 4080 16 GB VRAM.
#
# Usage:
#   ./scripts/inference/start_agnes_webui.sh
# Overrides:
#   N_CPU_MOE (default 30), CTX_SIZE (default 32768; raise to 131072 once fit is verified),
#   KV_TYPE (default q4_0), PORT (default 9932), QUANT (default IQ4_XS)
set -euo pipefail

server="$HOME/src/llama.cpp/build/bin/llama-server"
QUANT="${QUANT:-IQ4_XS}"
store="$HOME/models/Preyazz/Agnes-3.1-Flash-GGUF"
model="$store/Agnes-3.1-Flash-${QUANT}.gguf"
PORT="${PORT:-9932}"
CTX_SIZE="${CTX_SIZE:-32768}"
KV_TYPE="${KV_TYPE:-q4_0}"
N_CPU_MOE="${N_CPU_MOE:-26}"
LOAD_MODE="${LOAD_MODE:-none}"

[[ -x "$server" ]] || { echo "llama-server not found: $server" >&2; exit 1; }
[[ -f "$model" ]] || {
  echo "Model not found: $model" >&2
  echo "Download it first with: ./scripts/inference/download_agnes.sh" >&2
  exit 1
}

if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "Something is already serving on 127.0.0.1:$PORT (stop qwen4 first: ./scripts/shire.sh down qwen4)." >&2
  exit 1
fi

mem_gb=$(awk '/MemTotal/ {printf "%.0f", $2/1024/1024}' /proc/meminfo)
if (( mem_gb < 22 )); then
  echo "WARNING: WSL2 only sees ${mem_gb} GiB RAM. Agnes IQ4_XS needs ~24 GB system RAM." >&2
  echo "Run 'wsl --shutdown' in Windows PowerShell, then set memory=26GB in .wslconfig (C:\\Users\\<you>\\.wslconfig)." >&2
fi

echo "Starting Agnes-3.1-Flash (${QUANT}, ctx=${CTX_SIZE}, kv=${KV_TYPE}, n-cpu-moe=${N_CPU_MOE}, load-mode=${LOAD_MODE}) on http://127.0.0.1:${PORT}"
exec "$server" --model "$model" --alias agnes-3.1-flash-local \
  --host 127.0.0.1 --port "$PORT" --ctx-size "$CTX_SIZE" --parallel 1 \
  --n-gpu-layers 999 --n-cpu-moe "$N_CPU_MOE" --load-mode "$LOAD_MODE" \
  --flash-attn on --jinja \
  -ot "per_layer_token_embd.weight=CPU" \
  --cache-type-k "$KV_TYPE" --cache-type-v "$KV_TYPE" \
  --temp 1.0 --top-p 0.95 --top-k 20
