#!/usr/bin/env bash
# Install shared Python toolkit deps (pandas, matplotlib, openpyxl, playwright + Chromium)
# into ~/.local/share/homelab-tools/venv outside Git.
# Powers both data_analyst_mcp.py (:9902) and playwright_mcp.py (:9903).
# Usage: ./scripts/media/install_tools.sh [--upgrade]
set -euo pipefail

APP_HOME="${HOMELAB_TOOLS_HOME:-$HOME/.local/share/homelab-tools}"
VENV_DIR="$APP_HOME/venv"
PY_VER="${HOMELAB_TOOLS_PYTHON:-3.12}"

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || { echo "uv not found in PATH" >&2; exit 1; }
mkdir -p "$APP_HOME"

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python $PY_VER venv at $VENV_DIR..."
  uv venv --managed-python --python "$PY_VER" "$VENV_DIR"
fi

UPGRADE=()
[[ "${1:-}" == "--upgrade" ]] && UPGRADE=(--upgrade)

echo "Installing pandas, numpy, matplotlib, openpyxl, playwright..."
uv pip install --python "$VENV_DIR/bin/python" "${UPGRADE[@]}" \
  pandas numpy matplotlib openpyxl playwright

echo "Installing Playwright headless Chromium..."
"$VENV_DIR/bin/playwright" install chromium

echo "Installed homelab-tools at $VENV_DIR"
