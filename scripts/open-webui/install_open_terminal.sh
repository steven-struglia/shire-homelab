#!/usr/bin/env bash
# Install (or upgrade) Open Terminal into an isolated uv virtualenv outside Git.
# Enables native Google Antigravity CLI (`agy acp`) + Pi ACP inside Open WebUI.
# Usage: ./scripts/open-webui/install_open_terminal.sh [--upgrade]
set -euo pipefail

APP_HOME="${OPEN_TERMINAL_HOME:-$HOME/.local/share/homelab-open-terminal}"
VENV_DIR="$APP_HOME/venv"
PY_VER="${OPEN_TERMINAL_PYTHON:-3.12}"

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || {
  echo "uv not found in PATH" >&2
  exit 1
}

mkdir -p "$APP_HOME"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python $PY_VER venv at $VENV_DIR..."
  uv venv --managed-python --python "$PY_VER" "$VENV_DIR"
fi

INSTALL_ARGS=(open-terminal)
if [[ "${1:-}" == "--upgrade" ]]; then
  INSTALL_ARGS=(--upgrade open-terminal)
fi

echo "Installing open-terminal into $VENV_DIR..."
uv pip install --python "$VENV_DIR/bin/python" "${INSTALL_ARGS[@]}"

VERSION=$("$VENV_DIR/bin/python" -c "import importlib.metadata as m; print(m.version('open-terminal'))")
echo "Installed open-terminal $VERSION at $VENV_DIR"
