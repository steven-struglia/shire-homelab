#!/usr/bin/env bash
# Install faster-whisper + FastAPI into an isolated uv virtualenv outside Git.
# Usage: ./scripts/media/install_whisper.sh [--upgrade]
set -euo pipefail

APP_HOME="${WHISPER_HOME:-$HOME/.local/share/homelab-whisper}"
VENV_DIR="$APP_HOME/venv"
MODELS_DIR="${WHISPER_MODELS_DIR:-$HOME/models/whisper}"
PY_VER="${WHISPER_PYTHON:-3.12}"

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || { echo "uv not found in PATH" >&2; exit 1; }

mkdir -p "$APP_HOME" "$MODELS_DIR"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python $PY_VER venv at $VENV_DIR..."
  uv venv --managed-python --python "$PY_VER" "$VENV_DIR"
fi

UPGRADE=()
if [[ "${1:-}" == "--upgrade" ]]; then
  UPGRADE=(--upgrade)
fi

echo "Installing faster-whisper + FastAPI server deps into $VENV_DIR..."
uv pip install --python "$VENV_DIR/bin/python" "${UPGRADE[@]}" \
  faster-whisper fastapi uvicorn python-multipart

VER=$("$VENV_DIR/bin/python" -c "import importlib.metadata as m; print(m.version('faster-whisper'))")
echo "Installed faster-whisper $VER at $VENV_DIR (models dir: $MODELS_DIR)"
