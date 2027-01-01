#!/usr/bin/env bash
# Start the Local Workers MCP server on 127.0.0.1:9901/mcp.
# Exposes homelab-router roles as subagent tools for Antigravity / Open WebUI / agy CLI.
# Usage: ./scripts/gateway/start_workers_mcp.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
exec python3 "$REPO/gateway/local_workers_mcp.py" "$@"
