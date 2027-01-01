#!/usr/bin/env bash
# Start the Python Data & Chart MCP server on 127.0.0.1:9902/mcp.
# Usage: ./scripts/gateway/start_data_analyst_mcp.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
VENV="${HOMELAB_TOOLS_HOME:-$HOME/.local/share/homelab-tools}/venv"
[[ -x "$VENV/bin/python" ]] || { echo "Run ./scripts/media/install_tools.sh first" >&2; exit 1; }
exec "$VENV/bin/python" "$REPO/gateway/data_analyst_mcp.py" "$@"
