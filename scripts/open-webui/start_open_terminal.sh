#!/usr/bin/env bash
# Start Open Terminal bound to localhost so Open WebUI can run `agy acp`
# (Google Antigravity Pro/Ultra models) and workspace tools natively.
# Usage: ./scripts/open-webui/start_open_terminal.sh
# Env overrides: HOST (default 127.0.0.1), PORT (default 8001)
set -euo pipefail

APP_HOME="${OPEN_TERMINAL_HOME:-$HOME/.local/share/homelab-open-terminal}"
VENV_DIR="$APP_HOME/venv"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8001}"
KEY_FILE="${OPEN_TERMINAL_KEY_FILE:-$HOME/.config/homelab/open-terminal-key}"

if [[ ! -x "$VENV_DIR/bin/open-terminal" ]]; then
  echo "open-terminal is not installed at $VENV_DIR." >&2
  echo "Run: ./scripts/open-webui/install_open_terminal.sh" >&2
  exit 1
fi

mkdir -p "$(dirname "$KEY_FILE")"
if [[ ! -f "$KEY_FILE" ]]; then
  umask 077
  "$VENV_DIR/bin/python" -c "import secrets; print(secrets.token_urlsafe(32))" > "$KEY_FILE"
fi
API_KEY="$(<"$KEY_FILE")"

if command -v agy >/dev/null 2>&1; then
  export OPEN_TERMINAL_ANTIGRAVITY_COMMAND="${OPEN_TERMINAL_ANTIGRAVITY_COMMAND:-$(command -v agy)}"
  # Expose only Antigravity ACP models (hides pi/* ChatGPT/etc. entries in Open WebUI)
  export OPEN_TERMINAL_AGENTS="${OPEN_TERMINAL_AGENTS:-antigravity}"
  echo "Detected Antigravity CLI: $OPEN_TERMINAL_ANTIGRAVITY_COMMAND (agents: $OPEN_TERMINAL_AGENTS)"
else
  echo "Note: 'agy' CLI not found in PATH; antigravity/* models will not appear until agy is installed." >&2
fi

echo "Starting Open Terminal on http://$HOST:$PORT (key file: $KEY_FILE)"
exec "$VENV_DIR/bin/open-terminal" run --host "$HOST" --port "$PORT" --api-key "$API_KEY"
