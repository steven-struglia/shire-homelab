#!/usr/bin/env bash
# Phase 1 cutover helper: move /home/lab/projects/homelab -> /home/lab/projects/shire,
# restart repo-backed services from the new path (leaving qwen4/open-webui/open-terminal warm),
# and run ./scripts/shire.sh verify.
#
# Usage:
#   ./scripts/move_to_shire.sh --dry-run
#   ./scripts/move_to_shire.sh
set -euo pipefail

OLD_DIR="${OLD_DIR:-$HOME/projects/homelab}"
NEW_DIR="${NEW_DIR:-$HOME/projects/shire}"
DRY_RUN=0

if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
elif [[ -n "${1:-}" ]]; then
  echo "Usage: $0 [--dry-run]" >&2
  exit 1
fi

if [[ -d "$NEW_DIR" && ! -d "$OLD_DIR" ]]; then
  echo "Already moved: $NEW_DIR exists and $OLD_DIR does not."
  exit 0
fi

if [[ ! -d "$OLD_DIR" ]]; then
  echo "Source directory not found: $OLD_DIR" >&2
  exit 1
fi

if [[ -e "$NEW_DIR" ]]; then
  echo "Target path already exists: $NEW_DIR (refusing to overwrite or nest)." >&2
  exit 1
fi

# Services whose live processes execute files directly inside the repo directory.
# qwen4, open-webui, and open-terminal run from outside the repo and stay warm.
REPO_SERVICES=(router workers-mcp data-mcp browser-mcp worktree-mcp whisper)

svc_health_url() {
  case "$1" in
    router)       echo "http://127.0.0.1:9900/health" ;;
    workers-mcp)  echo "http://127.0.0.1:9901/health" ;;
    data-mcp)     echo "http://127.0.0.1:9902/health" ;;
    browser-mcp)  echo "http://127.0.0.1:9903/health" ;;
    worktree-mcp) echo "http://127.0.0.1:9904/health" ;;
    whisper)      echo "http://127.0.0.1:8002/health" ;;
  esac
}

RUNNING_SVCS=()
for svc in "${REPO_SERVICES[@]}"; do
  if curl -fsS --max-time 2 "$(svc_health_url "$svc")" >/dev/null 2>&1; then
    RUNNING_SVCS+=("$svc")
  fi
done

echo "Cutover plan:"
echo "  1. Stop repo-backed services: ${RUNNING_SVCS[*]:-(none running)}"
echo "  2. Move: $OLD_DIR -> $NEW_DIR"
echo "  3. Restart services from $NEW_DIR/scripts/shire.sh: ${RUNNING_SVCS[*]:-(none)}"
echo "  4. Verify: $NEW_DIR/scripts/shire.sh status && $NEW_DIR/scripts/shire.sh verify"

if (( DRY_RUN )); then
  echo "[dry-run] No changes made."
  exit 0
fi

for svc in "${RUNNING_SVCS[@]}"; do
  "$OLD_DIR/scripts/shire.sh" down "$svc"
done

cd "$HOME/projects"
mv "$OLD_DIR" "$NEW_DIR"
echo "Moved $OLD_DIR -> $NEW_DIR"

for svc in "${RUNNING_SVCS[@]}"; do
  "$NEW_DIR/scripts/shire.sh" up "$svc"
done

echo
"$NEW_DIR/scripts/shire.sh" status
echo
"$NEW_DIR/scripts/shire.sh" verify

echo
echo "Done! Update your shell directory with:"
echo "  cd $NEW_DIR"
