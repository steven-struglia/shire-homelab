#!/usr/bin/env bash
# Start the OpenAI-compatible Whisper STT server on 127.0.0.1:8002/v1.
# Defaults to WHISPER_DEVICE=cpu (int8, 0 VRAM) so it never fights Qwen4/Flux;
# override with WHISPER_DEVICE=cuda WHISPER_COMPUTE_TYPE=int8_float16 when 4080 is free.
# Usage: ./scripts/media/start_whisper.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
APP_HOME="${WHISPER_HOME:-$HOME/.local/share/homelab-whisper}"
VENV_DIR="$APP_HOME/venv"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8002}"

export WHISPER_MODEL="${WHISPER_MODEL:-large-v3-turbo}"
export WHISPER_DEVICE="${WHISPER_DEVICE:-cpu}"
export WHISPER_COMPUTE_TYPE="${WHISPER_COMPUTE_TYPE:-int8}"
export WHISPER_MODELS_DIR="${WHISPER_MODELS_DIR:-$HOME/models/whisper}"

if [[ ! -x "$VENV_DIR/bin/uvicorn" ]]; then
  echo "faster-whisper is not installed at $VENV_DIR." >&2
  echo "Run: ./scripts/media/install_whisper.sh" >&2
  exit 1
fi

echo "Starting Whisper STT ($WHISPER_MODEL, device=$WHISPER_DEVICE, compute=$WHISPER_COMPUTE_TYPE) on http://$HOST:$PORT/v1"
exec "$VENV_DIR/bin/uvicorn" --app-dir "$REPO" gateway.whisper_server:app --host "$HOST" --port "$PORT"
