#!/usr/bin/env bash
# Start Open WebUI connected to the homelab inference backend(s).
# Usage: ./scripts/open-webui/start_open_webui.sh
# Env overrides: HOST (default 127.0.0.1), PORT (default 8080)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
APP_HOME="${OPEN_WEBUI_HOME:-$HOME/.local/share/homelab-open-webui}"
VENV_DIR="$APP_HOME/venv"
export DATA_DIR="${DATA_DIR:-$APP_HOME/data}"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8080}"
SECRET_FILE="${OPEN_WEBUI_SECRET_FILE:-$HOME/.config/homelab/open-webui-secret}"
LOCAL_ENV="$HOME/.config/homelab/open-webui.env"

if [[ ! -x "$VENV_DIR/bin/open-webui" ]]; then
  echo "open-webui is not installed at $VENV_DIR." >&2
  echo "Run: ./scripts/open-webui/install_open_webui.sh" >&2
  exit 1
fi

mkdir -p "$DATA_DIR" "$(dirname "$SECRET_FILE")"

# Persist session signing key across restarts (kept outside Git)
if [[ ! -f "$SECRET_FILE" ]]; then
  umask 077
  "$VENV_DIR/bin/python" -c "import secrets; print(secrets.token_urlsafe(48))" > "$SECRET_FILE"
fi
export WEBUI_SECRET_KEY="$(<"$SECRET_FILE")"

# Load repo backend defaults, then optional machine-local overrides (for secrets/keys)
set -a
# shellcheck source=/dev/null
source "$REPO/configs/open-webui/backends.env"
if [[ -f "$LOCAL_ENV" ]]; then
  # shellcheck source=/dev/null
  source "$LOCAL_ENV"
fi
set +a

# Auto-wire local Open Terminal (for native `antigravity/*` via `agy acp`) if key exists
OT_KEY_FILE="${OPEN_TERMINAL_KEY_FILE:-$HOME/.config/homelab/open-terminal-key}"
OT_PORT="${OPEN_TERMINAL_PORT:-8001}"
if [[ -z "${MACHINE_CONNECTIONS:-}" && -f "$OT_KEY_FILE" ]]; then
  OT_KEY="$(<"$OT_KEY_FILE")"
  export MACHINE_CONNECTIONS="[{\"id\":\"local-homelab\",\"name\":\"Homelab (Antigravity ACP)\",\"enabled\":true,\"url\":\"http://127.0.0.1:${OT_PORT}\",\"path\":\"/openapi.json\",\"key\":\"${OT_KEY}\",\"auth_type\":\"bearer\"}]"
fi

# Quick non-blocking health check on Qwen4 (port 9932)
if ! curl -fsS --max-time 2 "http://127.0.0.1:9932/health" >/dev/null 2>&1; then
  echo "Note: Qwen4 is not currently running on http://127.0.0.1:9932." >&2
  echo "Start it in another terminal with: ./scripts/inference/start_qwen4_webui.sh" >&2
fi

# Keep Open WebUI's small embedding model (all-MiniLM-L6-v2) on CPU so 100% of
# the RTX 4080's 16 GB VRAM stays free for llama-server (Qwen4 needs >=13.8 GiB).
export CUDA_VISIBLE_DEVICES="${OPEN_WEBUI_CUDA_VISIBLE_DEVICES:-}"

echo "Starting Open WebUI on http://$HOST:$PORT (DATA_DIR=$DATA_DIR)"
exec "$VENV_DIR/bin/open-webui" serve --host "$HOST" --port "$PORT"
