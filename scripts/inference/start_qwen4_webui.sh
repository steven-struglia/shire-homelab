#!/usr/bin/env bash
# Start Qwen4-35B-A3B at 128k context (q4_0 KV cache) for Open WebUI / shared Windows desktop use.
# Using q4_0 KV cache halves KV VRAM vs q8_0, fitting 128k in ~12 GiB alongside Windows.
# Usage: ./scripts/inference/start_qwen4_webui.sh
# Overrides: CTX_SIZE (default 131072), KV_TYPE (default q4_0), PORT (default 9932), MIN_VRAM_MIB (default 11500)
set -euo pipefail

server="$HOME/src/llama.cpp/build/bin/llama-server"
store="$HOME/models/unsloth/Qwen4-35B-A3B-GGUF"
model="$store/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
PORT="${PORT:-9932}"
CTX_SIZE="${CTX_SIZE:-131072}"
KV_TYPE="${KV_TYPE:-q4_0}"
MIN_VRAM_MIB="${MIN_VRAM_MIB:-11500}"

nvidia_smi=nvidia-smi
if [[ -x /usr/lib/wsl/lib/nvidia-smi ]]; then
  nvidia_smi=/usr/lib/wsl/lib/nvidia-smi
fi

# Free-VRAM probe: NVIDIA via nvidia-smi; AMD/other hosts skip the guard
# (rocm-smi's output format varies across ROCm releases, so don't guess it).
free_vram_mib() {
  if "$nvidia_smi" >/dev/null 2>&1; then
    "$nvidia_smi" --query-gpu=memory.free --format=csv,noheader,nounits
  else
    echo ""
  fi
}

[[ -x "$server" ]] || { echo "llama-server not found: $server" >&2; exit 1; }
[[ -f "$model" ]] || {
  echo "Model not found: $model" >&2
  echo "Download it first with ./scripts/inference/try_qwen4.sh" >&2
  exit 1
}

if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "Something is already serving on 127.0.0.1:$PORT; refusing to start a second server." >&2
  exit 1
fi

free_mib=$(free_vram_mib)
if [[ -n "$free_mib" ]]; then
  if (( free_mib < MIN_VRAM_MIB )); then
    echo "Only ${free_mib} MiB VRAM free; need at least ${MIN_VRAM_MIB} MiB for ctx=${CTX_SIZE}." >&2
    exit 1
  fi
else
  echo "[warn] No VRAM probe available for this GPU; starting without the free-VRAM guard."
fi

echo "Starting Qwen4 (ctx=${CTX_SIZE}, kv=${KV_TYPE}, free VRAM=${free_mib:-unknown} MiB) on http://127.0.0.1:${PORT} (Ctrl+C to stop)"
exec "$server" --model "$model" --alias qwen4-local \
  --host 127.0.0.1 --port "$PORT" --ctx-size "$CTX_SIZE" --parallel 1 \
  --n-gpu-layers all --fit off --flash-attn on --jinja \
  --lazy-mode auto --cache-type-k "$KV_TYPE" --cache-type-v "$KV_TYPE"
