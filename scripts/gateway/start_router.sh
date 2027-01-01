#!/usr/bin/env bash
# Start the engine-agnostic homelab model router on 127.0.0.1:9900/v1.
# Usage: ./scripts/gateway/start_router.sh
set -euo pipefail

REPO="$(cd "$(dirname "$0")/../.." && pwd)"

# shellcheck source=/dev/null
source "$REPO/scripts/gateway/gateway_python.sh"
GATEWAY_PY="$(gateway_python || true)"
if [[ -z "$GATEWAY_PY" ]]; then
  echo "ERROR: No suitable Python 3.12+ interpreter found." >&2
  exit 1
fi

LOCAL_ENV="$HOME/.config/homelab/router.env"

if [[ -f "$LOCAL_ENV" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "$LOCAL_ENV"
  set +a
fi

exec "$GATEWAY_PY" "$REPO/gateway/router.py" --config "$REPO/configs/router/routes.toml" "$@"
