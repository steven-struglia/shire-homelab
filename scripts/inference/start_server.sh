#!/usr/bin/env bash
# Start the llama.cpp router on localhost only. Foreground by default; Ctrl+C stops it.
# Logs: pass -lv 4 for buffer sizes and template details.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
BIN="${LLAMA_BIN:-$HOME/src/llama.cpp/build/bin}"
PORT="${PORT:-9931}"
KEY_FILE="${LLAMA_API_KEY_FILE:-$HOME/.config/homelab/llama-api-key}"

AUTH=()
if [[ -f "$KEY_FILE" ]]; then
  AUTH=(--api-key-file "$KEY_FILE")
else
  echo "warning: $KEY_FILE not found; starting WITHOUT an API key" >&2
fi

if curl -fsS "127.0.0.1:$PORT/health" >/dev/null 2>&1; then
  echo "Something is already serving on 127.0.0.1:$PORT; refusing to start a second server." >&2
  exit 1
fi

exec "$BIN/llama" serve \
  --host 127.0.0.1 --port "$PORT" \
  --models-preset "$REPO/configs/backends/llama/presets.ini" \
  --models-max 1 \
  "${AUTH[@]}" \
  "$@"
