#!/usr/bin/env bash
# Compatibility wrapper — scripts/homelab.sh was renamed to scripts/shire.sh.
set -euo pipefail
echo "[deprecated] scripts/homelab.sh -> use scripts/shire.sh" >&2
exec "$(cd "$(dirname "$0")" && pwd)/shire.sh" "$@"
