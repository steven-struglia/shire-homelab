#!/usr/bin/env bash
# Start ComfyUI on 127.0.0.1:8188 for Open WebUI image generation (Flux/SDXL).
# Note: On a 16 GB RTX 4080, stop Qwen4 before running Flux so ComfyUI has full VRAM.
# Usage: ./scripts/media/start_comfyui.sh
# Overrides: HOST (default 127.0.0.1), PORT (default 8188)
set -euo pipefail

APP_HOME="${COMFYUI_HOME:-$HOME/.local/share/homelab-comfyui}"
SRC_DIR="$APP_HOME/ComfyUI"
VENV_DIR="$APP_HOME/venv"
EXTRA_PATHS="$APP_HOME/extra_model_paths.yaml"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8188}"

if [[ ! -x "$VENV_DIR/bin/python" || ! -f "$SRC_DIR/main.py" ]]; then
  echo "ComfyUI is not installed at $APP_HOME." >&2
  echo "Run: ./scripts/media/install_comfyui.sh" >&2
  exit 1
fi

echo "Starting ComfyUI on http://$HOST:$PORT (extra_model_paths=$EXTRA_PATHS)"
exec "$VENV_DIR/bin/python" "$SRC_DIR/main.py" \
  --listen "$HOST" \
  --port "$PORT" \
  --extra-model-paths-config "$EXTRA_PATHS" \
  "$@"
