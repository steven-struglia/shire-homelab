#!/usr/bin/env bash
# One-time host prerequisites for a fresh Shire node (Ubuntu 22.04/24.04/26.04, WSL2).
# Distribution-independent: distro-neutral apt build deps (no version-pinned python),
# system-wide uv (/usr/local/bin), uv-managed Python 3.12 for the invoking user,
# and CUDA (NVIDIA) or ROCm (AMD) userland.
#
# Usage: sudo ./scripts/setup_host.sh
#        sudo env KEY=VAL ./scripts/setup_host.sh   (safe on sudo-rs; no -E needed)
#        ./scripts/setup_host.sh --no-sudo          (dry-check report; no changes)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
export PATH="/usr/local/bin:/usr/sbin:/sbin:$PATH"

# shellcheck source=lib/os_and_user.sh
source "$REPO/scripts/lib/os_and_user.sh"
# shellcheck source=lib/cuda_helpers.sh
source "$REPO/scripts/lib/cuda_helpers.sh"
# shellcheck source=lib/rocm_helpers.sh
source "$REPO/scripts/lib/rocm_helpers.sh"
# shellcheck source=lib/gpu_install.sh
source "$REPO/scripts/lib/gpu_install.sh"

DRY_RUN=0
if [[ "${1:-}" == "--no-sudo" ]]; then
  DRY_RUN=1
  echo "[check] Running in report mode (no changes will be made)."
elif [[ "$(id -u)" -ne 0 ]]; then
  echo "Run with sudo: sudo ./scripts/setup_host.sh (or --no-sudo for dry-check)." >&2
  exit 1
fi

log()  { printf '[host] %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

shire_resolve_target_user
log "Target user: $SHIRE_TARGET_USER (home: $SHIRE_TARGET_HOME)"

run_as_target_user() {
  if [[ "$(id -u)" -eq 0 && "$SHIRE_TARGET_USER" != "root" ]]; then
    runuser -u "$SHIRE_TARGET_USER" -- env \
      "HOME=$SHIRE_TARGET_HOME" \
      "PATH=/usr/local/bin:$SHIRE_TARGET_HOME/.local/bin:/usr/bin:/bin" \
      "$@"
  else
    "$@"
  fi
}

# --- 1. Distribution-independent system build packages (no version-pinned Python) ---
need_pkgs=(build-essential cmake ninja-build git curl ca-certificates)
missing_pkgs=()
for p in cc cmake ninja git curl; do have "$p" || missing_pkgs+=("$p"); done
[[ -f /etc/ssl/certs/ca-certificates.crt ]] || missing_pkgs+=(ca-certificates)
if (( ${#missing_pkgs[@]} > 0 )); then
  log "Missing system tools: ${missing_pkgs[*]}"
  (( DRY_RUN )) && { echo "Run: sudo ./scripts/setup_host.sh"; exit 1; }
  apt-get update && apt-get install -y "${need_pkgs[@]}"
else
  log "System build packages already present."
fi

# --- 2. uv (system-wide in /usr/local/bin so sudo-rs HOME/PATH stripping cannot hide it) ---
UV_BIN="$(shire_find_uv "$SHIRE_TARGET_HOME" || true)"
if [[ -n "$UV_BIN" ]]; then
  log "uv already installed at $UV_BIN."
else
  log "Installing uv into /usr/local/bin..."
  (( DRY_RUN )) && { echo "Run: sudo ./scripts/setup_host.sh"; exit 1; }
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
  UV_BIN="/usr/local/bin/uv"
fi

# --- 3. uv-managed Python 3.12 (owned by invoking user, distro-independent) ---
if [[ -x "$UV_BIN" ]]; then
  managed_py="$(run_as_target_user "$UV_BIN" python find --managed-python 3.12 2>/dev/null || true)"
  if [[ -n "$managed_py" ]]; then
    log "uv-managed Python 3.12 already present ($managed_py)."
  elif (( DRY_RUN )); then
    log "uv-managed Python 3.12 not yet installed (would run: uv python install 3.12)."
  else
    log "Installing uv-managed Python 3.12 for $SHIRE_TARGET_USER..."
    run_as_target_user "$UV_BIN" python install 3.12
  fi
fi

# --- 4. GPU backend: CUDA (NVIDIA) or ROCm (AMD) ---
GPU_KIND="$(shire_detect_gpu_backend)"
log "Detected GPU backend: $GPU_KIND"

if [[ "$GPU_KIND" == "nvidia" ]]; then
  CUDA_FOUND="$(shire_find_cuda_home || true)"
  if [[ -n "$CUDA_FOUND" ]]; then
    log "CUDA toolkit found at $CUDA_FOUND ($("$CUDA_FOUND/bin/nvcc" --version | tail -1))"
  elif (( DRY_RUN )); then
    log "CUDA toolkit missing (would install from NVIDIA repo '$(shire_resolve_cuda_repo)')."
    exit 1
  else
    shire_install_cuda_toolkit
  fi
elif [[ "$GPU_KIND" == "amd" ]]; then
  (( DRY_RUN )) || shire_ensure_amd_groups "$SHIRE_TARGET_USER"
  ROCM_FOUND="$(shire_find_rocm_home || true)"
  if [[ -n "$ROCM_FOUND" ]]; then
    log "ROCm already installed at $ROCM_FOUND."
  elif (( DRY_RUN )); then
    shire_resolve_rocm_install
    log "ROCm missing (would install $SHIRE_ROCM_RESOLVED_VERSION/$SHIRE_ROCM_RESOLVED_CODENAME via $SHIRE_ROCM_INSTALL_MODE)."
    exit 1
  else
    shire_install_rocm_userland
  fi
else
  log "No NVIDIA/AMD GPU detected (GPU_KIND=none)."
  log "CPU-only llama.cpp is possible but will be slow; ask before relying on it."
fi

log "Host prerequisites complete."
log "Next: ./scripts/setup.sh   (installs llama.cpp + Qwen4 + venvs, then launches the stack)"