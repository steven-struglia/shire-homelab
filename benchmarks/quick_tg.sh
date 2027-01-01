#!/usr/bin/env bash
# ~30 s generation-speed check, for comparing background GPU load (wallpapers, apps).
# Usage: benchmarks/quick_tg.sh [label]     e.g. benchmarks/quick_tg.sh wallpaper_paused
# Needs no model loaded in the router (unload via /llama in Pi) or the router stopped.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
BENCH="${LLAMA_BIN:-$HOME/src/llama.cpp/build/bin}/llama-bench"
MODEL="$HOME/models/bartowski/Qwen_Qwen3.5-9B-GGUF/Qwen_Qwen3.5-9B-Q5_K_M.gguf"
LABEL="${1:-unlabeled}"
OUT="$REPO/benchmarks/results/raw/quick_tg_$(date +%Y%m%d_%H%M%S)_$LABEL.jsonl"

before=$(nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader)
echo "[$LABEL] GPU before run (VRAM used, util): $before"
if (( $(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits) > 5000 )); then
  echo "More than 5 GB VRAM in use: is a model still loaded? Unload it first." >&2; exit 1
fi

"$BENCH" -m "$MODEL" -ngl 99 -fa on -p 0 -n 128 -r 7 -o jsonl > "$OUT"
python3 - "$OUT" "$LABEL" "$before" <<'EOF'
import json, statistics, sys
r = json.loads(open(sys.argv[1]).readline())
s = sorted(r["samples_ts"])
print(f"[{sys.argv[2]}] tg128 median {statistics.median(s):.1f} t/s  (min {s[0]:.1f}, max {s[-1]:.1f}, n={len(s)})  background: {sys.argv[3]}")
EOF
