#!/usr/bin/env bash
# Install (or upgrade) Open WebUI into an isolated uv virtualenv outside Git.
# Usage: ./scripts/open-webui/install_open_webui.sh [--upgrade]
set -euo pipefail

APP_HOME="${OPEN_WEBUI_HOME:-$HOME/.local/share/homelab-open-webui}"
VENV_DIR="$APP_HOME/venv"
DATA_DIR="$APP_HOME/data"
PY_VER="${OPEN_WEBUI_PYTHON:-3.12}"

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || {
  echo "uv not found in PATH" >&2
  exit 1
}

mkdir -p "$APP_HOME" "$DATA_DIR"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python $PY_VER venv at $VENV_DIR..."
  uv venv --managed-python --python "$PY_VER" "$VENV_DIR"
fi

INSTALL_ARGS=(open-webui)
if [[ "${1:-}" == "--upgrade" ]]; then
  INSTALL_ARGS=(--upgrade open-webui)
fi

echo "Installing open-webui into $VENV_DIR..."
uv pip install --python "$VENV_DIR/bin/python" "${INSTALL_ARGS[@]}"

VERSION=$("$VENV_DIR/bin/python" -c "import importlib.metadata as m; print(m.version('open-webui'))")
echo "Installed open-webui $VERSION"
echo "  venv:     $VENV_DIR"
echo "  data dir: $DATA_DIR"
