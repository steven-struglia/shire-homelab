#!/usr/bin/env bash
# Generate (and on macOS, load) LaunchAgent plists for the always-on Mac Studio hub.
# Manages: router, workers-mcp, data-mcp, browser-mcp, worktree-mcp, open-terminal, open-webui.
#
# Usage:
#   ./scripts/install_launchd.sh             # macOS: writes & loads ~/Library/LaunchAgents/com.homelab.*.plist
#   ./scripts/install_launchd.sh --dry-run   # any OS: renders & validates XML plists into a temp dir
#   ./scripts/install_launchd.sh --uninstall # macOS: unloads & removes all com.homelab.*.plist
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
MODE="install"
[[ "${1:-}" == "--dry-run" ]] && MODE="dry-run"
[[ "${1:-}" == "--uninstall" ]] && MODE="uninstall"

SERVICES=(
  "router:$REPO/scripts/gateway/start_router.sh"
  "workers-mcp:$REPO/scripts/gateway/start_workers_mcp.sh"
  "data-mcp:$REPO/scripts/gateway/start_data_analyst_mcp.sh"
  "browser-mcp:$REPO/scripts/gateway/start_playwright_mcp.sh"
  "worktree-mcp:$REPO/scripts/gateway/start_worktree_mcp.sh"
  "open-terminal:$REPO/scripts/open-webui/start_open_terminal.sh"
  "open-webui:$REPO/scripts/open-webui/start_open_webui.sh"
)

LOG_DIR="$HOME/.local/state/homelab/logs"
AGENT_DIR="$HOME/Library/LaunchAgents"
LAUNCH_PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

if [[ "$MODE" == "uninstall" ]]; then
  for entry in "${SERVICES[@]}"; do
    name="${entry%%:*}"
    plist="$AGENT_DIR/com.homelab.${name}.plist"
    if [[ -f "$plist" ]]; then
      launchctl unload "$plist" 2>/dev/null || true
      rm -f "$plist"
      echo "Removed $plist"
    fi
  done
  exit 0
fi

if [[ "$MODE" == "install" && "$(uname -s)" != "Darwin" ]]; then
  echo "install_launchd.sh is for macOS (Mac Studio). Use --dry-run to validate plist generation on Linux." >&2
  exit 1
fi

if [[ "$MODE" == "dry-run" ]]; then
  OUT_DIR="$(mktemp -d)"
  trap 'rm -rf "$OUT_DIR"' EXIT
else
  OUT_DIR="$AGENT_DIR"
  mkdir -p "$OUT_DIR" "$LOG_DIR"
fi

for entry in "${SERVICES[@]}"; do
  name="${entry%%:*}"
  script="${entry#*:}"
  label="com.homelab.${name}"
  plist="$OUT_DIR/${label}.plist"

  cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>${script}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${REPO}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key>
    <string>${HOME}</string>
    <key>PATH</key>
    <string>${LAUNCH_PATH}</string>
  </dict>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>${LOG_DIR}/${name}.log</string>
  <key>StandardErrorPath</key>
  <string>${LOG_DIR}/${name}.log</string>
</dict>
</plist>
EOF

  python3 -c "import plistlib, sys; plistlib.load(open(sys.argv[1], 'rb'))" "$plist"
  if [[ "$MODE" == "install" ]]; then
    launchctl unload "$plist" 2>/dev/null || true
    launchctl load -w "$plist"
    echo "Loaded $label -> $plist"
  else
    echo "Valid plist: $label ($script)"
  fi
done
