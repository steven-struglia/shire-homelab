#!/usr/bin/env bash
# Enable Open WebUI context compaction, backed by the homelab/fast router role.
#
#   ./scripts/open-webui/enable_compaction.sh            # preview (no changes)
#   ./scripts/open-webui/enable_compaction.sh --apply    # write to webui.db
#
# What it does:
#   1. Backs up DATA_DIR/webui.db to webui.db.bak-<timestamp> (skipped if one exists).
#   2. Flips chat.context_compaction.enable        -> 'true'
#   3. Sets    chat.context_compaction.model      -> '"homelab/fast"'
#   4. Leaves token_threshold at 80000 and retention_percentage at 40 (defaults).
#
# Why the DB and not just env: ENABLE_PERSISTENT_CONFIG=true seeds settings from
# backends.env on FIRST boot only. On an existing install the seeded row wins,
# so the live DB must be updated for the change to take effect. The backends.env
# lines added here cover a fresh clone (e.g. Mac Studio) seeding the same values.
#
# Stop Open WebUI before running with --apply, then restart it. The config row is
# read per request (utils/context_compaction.py::_load_config), so a restart is
# the clean way to pick it up.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
APP_HOME="${OPEN_WEBUI_HOME:-$HOME/.local/share/homelab-open-webui}"
DB="$APP_HOME/data/webui.db"
BACKENDS_ENV="$REPO/configs/open-webui/backends.env"
COMPACTION_MODEL="homelab/fast"
PYTHON="${PYTHON:-python3}"

APPLY=0
if [[ "${1:-}" == "--apply" ]]; then
  APPLY=1
elif [[ -n "${1:-}" ]]; then
  echo "Unknown argument: $1" >&2
  echo "Usage: $0 [--apply]" >&2
  exit 2
fi

if [[ ! -f "$DB" ]]; then
  echo "webui.db not found at $DB." >&2
  echo "Set OPEN_WEBUI_HOME if your install lives elsewhere." >&2
  exit 1
fi

echo "Target DB:  $DB"
echo "Model:      $COMPACTION_MODEL"
echo

# --- Current state ---------------------------------------------------------
echo "Current compaction config:"
"$PYTHON" - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
for key, value in db.execute(
    "SELECT key, value FROM config WHERE key LIKE 'chat.context_compaction%'"
):
    print(f"  {key} = {value!r}")
PY
echo

if [[ "$APPLY" -eq 0 ]]; then
  echo "Preview only — nothing written. Re-run with --apply to write."
  exit 0
fi

# --- Backup ----------------------------------------------------------------
if ls "$APP_HOME"/data/webui.db.bak-* >/dev/null 2>&1; then
  echo "A backup already exists; leaving it in place:"
  ls -1 "$APP_HOME"/data/webui.db.bak-* | sed 's/^/  /'
else
  BACKUP="$APP_HOME/data/webui.db.bak-$(date +%Y%m%d-%H%M%S)"
  cp -p "$DB" "$BACKUP"
  echo "Backed up to $BACKUP"
fi
echo

# --- Update the config rows ------------------------------------------------
# config.value is a JSON column; booleans/strings are stored as JSON text
# ('true' / '"homelab/fast"'), matching what Config.upsert writes.
"$PYTHON" - "$DB" "$COMPACTION_MODEL" <<'PY'
import json, sqlite3, sys, time

db_path, model = sys.argv[1], sys.argv[2]
now = int(time.time())
updates = {
    "chat.context_compaction.enable": "true",
    "chat.context_compaction.model": json.dumps(model),
}

db = sqlite3.connect(db_path)
for key, value in updates.items():
    cur = db.execute(
        "UPDATE config SET value = ?, updated_at = ? WHERE key = ?",
        (value, now, key),
    )
    if cur.rowcount == 0:
        db.execute(
            "INSERT INTO config (key, value, updated_at) VALUES (?, ?, ?)",
            (key, value, now),
        )
        print(f"  inserted {key} = {value}")
    else:
        print(f"  updated  {key} = {value}")
db.commit()
db.close()
PY
echo

# --- Verify ----------------------------------------------------------------
echo "Config after update:"
"$PYTHON" - "$DB" <<'PY'
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
for key, value in db.execute(
    "SELECT key, value FROM config WHERE key LIKE 'chat.context_compaction%'"
):
    print(f"  {key} = {value!r}")
PY
echo

# --- backends.env (fresh-clone seeding) ------------------------------------
if grep -q '^ENABLE_CONTEXT_COMPACTION=' "$BACKENDS_ENV"; then
  echo "backends.env already sets ENABLE_CONTEXT_COMPACTION; leaving it alone."
else
  cat >> "$BACKENDS_ENV" <<EOF

# --- Context compaction (automatic history summarization) ---
# Seeded on first boot of a fresh DATA_DIR. On an existing install the DB row
# wins, so use scripts/open-webui/enable_compaction.sh --apply to change it.
ENABLE_CONTEXT_COMPACTION="true"
CONTEXT_COMPACTION_MODEL="$COMPACTION_MODEL"
CONTEXT_COMPACTION_TOKEN_THRESHOLD="80000"
CONTEXT_COMPACTION_RETENTION_PERCENTAGE="40"
EOF
  echo "Appended compaction env lines to $BACKENDS_ENV"
fi
echo

echo "Done. Restart Open WebUI to pick up the change:"
echo "  ./scripts/open-webui/start_open_webui.sh"
