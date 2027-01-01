#!/usr/bin/env bash
# Start the Local Workers MCP server on 127.0.0.1:9901/mcp.
# Exposes homelab-router roles as subagent tools for Antigravity / Open WebUI / agy CLI.
# Usage: ./scripts/gateway/start_workers_mcp.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"

# shellcheck source=/dev/null
source "$REPO/scripts/gateway/gateway_python.sh"
GATEWAY_PY="$(gateway_python || true)"
if [[ -z "$GATEWAY_PY" ]]; then
  echo "ERROR: No suitable Python 3.12+ interpreter found." >&2
  exit 1
fi

exec "$GATEWAY_PY" "$REPO/gateway/local_workers_mcp.py" "$@"
