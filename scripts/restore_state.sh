#!/usr/bin/env bash
# Restore a homelab state backup archive created by scripts/backup_state.sh.
# Intended for clean migration to the Mac Studio or disaster recovery.
#
# Usage:
#   ./scripts/restore_state.sh /path/to/homelab-state-YYYYMMDD_HHMMSS.tar.gz
set -euo pipefail

ARCHIVE="${1:-}"
[[ -n "$ARCHIVE" && -f "$ARCHIVE" ]] || {
  echo "Usage: $0 /path/to/homelab-state-YYYYMMDD_HHMMSS.tar.gz" >&2
  exit 1
}

if curl -fsS --max-time 2 http://127.0.0.1:8080/health >/dev/null 2>&1; then
  echo "Open WebUI is currently running on :8080. Stop it first (./scripts/homelab.sh down open-webui) before restoring." >&2
  exit 1
fi

OWUI_DATA="${DATA_DIR:-$HOME/.local/share/homelab-open-webui/data}"
CFG_DIR="$HOME/.config/homelab"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

tar -xzf "$ARCHIVE" -C "$STAGE"
mkdir -p "$OWUI_DATA" "$CFG_DIR"

if [[ -f "$STAGE/open-webui-data/webui.db" ]]; then
  cp -a "$STAGE/open-webui-data/webui.db" "$OWUI_DATA/webui.db"
  rm -f "$OWUI_DATA/webui.db-wal" "$OWUI_DATA/webui.db-shm"
  echo "Restored $OWUI_DATA/webui.db"
fi

if [[ -d "$STAGE/open-webui-data/uploads" ]]; then
  mkdir -p "$OWUI_DATA/uploads"
  cp -a "$STAGE/open-webui-data/uploads/." "$OWUI_DATA/uploads/"
  echo "Restored $OWUI_DATA/uploads/"
fi

if [[ -d "$STAGE/config-homelab" ]]; then
  umask 077
  cp -a "$STAGE/config-homelab/." "$CFG_DIR/"
  chmod 600 "$CFG_DIR"/* 2>/dev/null || true
  echo "Restored $CFG_DIR/"
fi

echo "Restore complete. Start the stack with: ./scripts/homelab.sh up llm"
