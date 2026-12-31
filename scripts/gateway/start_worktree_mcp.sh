#!/usr/bin/env bash
# Start the isolated Git-Worktree Coding MCP server on 127.0.0.1:9904/mcp.
# Usage: ./scripts/gateway/start_worktree_mcp.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
exec python3 "$REPO/gateway/repo_worktree_mcp.py" "$@"
