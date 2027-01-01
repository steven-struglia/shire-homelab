#!/usr/bin/env bash
# Safe hot-backup of stateful homelab data (Open WebUI SQLite DB + uploads + ~/.config/homelab).
# Uses Python's sqlite3 online backup API so it never corrupts webui.db while Open WebUI is running.
#
# Usage:
#   ./scripts/backup_state.sh
#   RCLONE_REMOTE="gdrive-crypt:homelab-backups" ./scripts/backup_state.sh
set -euo pipefail

OWUI_DATA="${DATA_DIR:-$HOME/.local/share/homelab-open-webui/data}"
CFG_DIR="$HOME/.config/homelab"
BACKUP_DIR="${HOMELAB_BACKUP_DIR:-$HOME/.local/state/homelab/backups}"
KEEP_BACKUPS="${KEEP_BACKUPS:-10}"
RCLONE_REMOTE="${RCLONE_REMOTE:-}"

mkdir -p "$BACKUP_DIR"
TS="$(date -u +%Y%m%d_%H%M%S)"
STAGE="$(mktemp -d)"
ARCHIVE="$BACKUP_DIR/homelab-state-${TS}.tar.gz"
trap 'rm -rf "$STAGE"' EXIT

umask 077
mkdir -p "$STAGE/open-webui-data" "$STAGE/config-homelab"

# 1. Online hot-backup of Open WebUI SQLite DB (safe while live)
if [[ -f "$OWUI_DATA/webui.db" ]]; then
  python3 - "$OWUI_DATA/webui.db" "$STAGE/open-webui-data/webui.db" <<'EOF'
import sqlite3, sys
src = sqlite3.connect(sys.argv[1])
dst = sqlite3.connect(sys.argv[2])
with dst:
    src.backup(dst)
dst.close()
src.close()
EOF
  echo "Backed up webui.db (online SQLite snapshot)"
else
  echo "Note: $OWUI_DATA/webui.db not found; skipping DB."
fi

# 2. Uploads / user files (excluding caches & raw db/wal/shm files)
if [[ -d "$OWUI_DATA/uploads" ]]; then
  cp -a "$OWUI_DATA/uploads" "$STAGE/open-webui-data/uploads"
  echo "Backed up open-webui uploads/"
fi

# 3. Local secrets & overrides (~/.config/homelab)
if [[ -d "$CFG_DIR" ]]; then
  cp -a "$CFG_DIR/." "$STAGE/config-homelab/"
  echo "Backed up ~/.config/homelab/"
fi

tar -C "$STAGE" -czf "$ARCHIVE" .
chmod 600 "$ARCHIVE"
echo "Created archive: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"

# 4. Prune old local backups beyond KEEP_BACKUPS
mapfile -t old_archives < <(ls -1t "$BACKUP_DIR"/homelab-state-*.tar.gz 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)))
if (( ${#old_archives[@]} > 0 )); then
  rm -f "${old_archives[@]}"
  echo "Pruned ${#old_archives[@]} old local archive(s) (keeping latest $KEEP_BACKUPS)"
fi

# 5. Optional encrypted upload to Google One / AI Ultra via rclone
if [[ -n "$RCLONE_REMOTE" ]]; then
  command -v rclone >/dev/null 2>&1 || { echo "rclone not installed; skipping remote upload" >&2; exit 1; }
  echo "Uploading to $RCLONE_REMOTE..."
  rclone copy "$ARCHIVE" "$RCLONE_REMOTE"
  echo "Uploaded to $RCLONE_REMOTE/$(basename "$ARCHIVE")"
fi
