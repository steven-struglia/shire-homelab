#!/usr/bin/env bash
# Resolve a Python 3.12+ interpreter for gateway scripts (gateway/router.py
# imports stdlib tomllib). Distribution-independent: prefers a uv-managed
# Python 3.12 so Ubuntu 22.04 (3.10), 24.04 (3.12), and 26.04 (3.14) all run
# on the same pinned 3.12 runtime.
#
# Usage: source this file, then call `GATEWAY_PY=$(gateway_python)`.
# Order of preference:
#   1. $SHIRE_GATEWAY_PYTHON (explicit override)
#   2. uv-managed Python 3.12 (`uv python find --managed-python 3.12`)
#   3. any Python 3.12 discovered by uv (`uv python find 3.12`)
#   4. system python3, if >= 3.12
gateway_python() {
  if [[ -n "${SHIRE_GATEWAY_PYTHON:-}" ]]; then
    printf '%s\n' "$SHIRE_GATEWAY_PYTHON"
    return 0
  fi
  local uv_bin="" cand
  for cand in /usr/local/bin/uv "$(command -v uv 2>/dev/null || true)" "${HOME:+$HOME/.local/bin/uv}"; do
    if [[ -n "$cand" && -x "$cand" ]]; then
      uv_bin="$cand"
      break
    fi
  done
  if [[ -n "$uv_bin" ]]; then
    "$uv_bin" python find --managed-python 3.12 2>/dev/null && return 0
    "$uv_bin" python find 3.12 2>/dev/null && return 0
  fi
  if command -v python3 >/dev/null 2>&1 && \
     python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; then
    command -v python3
    return 0
  fi
  return 1
}
