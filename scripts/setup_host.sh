#!/usr/bin/env bash
# One-time host prerequisites for a fresh Shire node (Ubuntu 24.04+ / WSL2).
# GPU backend is auto-detected:
#   NVIDIA (nvidia-smi works)  -> CUDA 12.8 toolkit (pinned, sm_89+)
#   AMD  (Radeon /dev/kfd)     -> ROCm 7.x userland (pinned, gfx1030 = 7900 XTX/XT)
# Also installs system build deps (via apt) and `uv`. Everything else (Python
# venvs, llama.cpp, model weights) is installed by setup.sh into $HOME, outside
# the repo.
#
# Idempotent: re-running skips steps already satisfied.
# Usage: sudo -E ./scripts/setup_host.sh          (normal run, prompts for apt password once)
#        ./scripts/setup_host.sh --no-sudo        (dry check: report what would be installed)
set -euo pipefail

SUDO=""
RUN_AS=root
if [[ "${1:-}" == "--no-sudo" ]]; then
  SUDO=""
  RUN_AS="$(id -un)"
  echo "[check] Running in report mode (no changes will be made)."
fi

log() { printf '[host] %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# --- GPU backend detection ---------------------------------------------------
# ROCm on gfx1030 (RX 7900 XTX/XT) needs a small build-time flag; see setup.sh.
ROCM_VERSION="${SHIRE_ROCM_VERSION:-7.2.4}"   # pinned ROCm line for the AMD repo
# Verified 200 at repo.radeon.com (repo layout: /amdgpu-install/<ver>/ubuntu/noble/).
# The package name carries AMD's vendor build number (70204 = build of 7.2.4);
# it can't be derived from the version, so it's pinned alongside it.
ROCM_INSTALL_PKG="${SHIRE_ROCM_INSTALL_PKG:-amdgpu-install_${ROCM_VERSION}.70204-1_all.deb}"

# --- CUDA toolkit location (pinned for reproducibility) ----------------------
# CUDA 12.8 added sm_120; 12.6 covers everything through Blackwell's first cut.
# We pin 12.8 because the friend's GPU may be newer than sm_89. Override with
# CUDA_HOME to point at an existing install.
CUDA_HOME="${CUDA_HOME:-/usr/local/cuda-12.8}"

# Package list is installed only when something is missing; apt is idempotent.
need_pkgs=(build-essential cmake ninja-build git curl ca-certificates python3.12)
missing_pkgs=()
for p in cc cmake ninja git curl; do
  have "$p" || missing_pkgs+=("$p")
done
if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,12) else 1)' 2>/dev/null; then
  :
else
  missing_pkgs+=("python>=3.12")
fi

if (( ${#missing_pkgs[@]} > 0 )); then
  log "Missing: ${missing_pkgs[*]}"
  log "Installing apt prerequisites (this can take a few minutes)..."
  if [[ "$RUN_AS" == "root" ]]; then
    apt-get update
    apt-get install -y "${need_pkgs[@]}"
  else
    echo "Run: sudo -E ./scripts/setup_host.sh"
    exit 1
  fi
else
  log "System packages and Python >=3.12 already present."
fi

# --- uv (Python launcher used by all repo venvs) -----------------------------
if have uv || [[ -x "$HOME/.local/bin/uv" ]]; then
  log "uv already installed."
else
  log "Installing uv..."
  if [[ "$RUN_AS" == "root" ]]; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    echo "Re-run with sudo -E, or install uv yourself: curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
  fi
fi

# --- GPU backend: CUDA (NVIDIA) or ROCm (AMD) --------------------------------
if [[ -x /usr/lib/wsl/lib/nvidia-smi ]] && /usr/lib/wsl/lib/nvidia-smi >/dev/null 2>&1; then
  GPU_KIND=nvidia
elif command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  GPU_KIND=nvidia
elif [[ -e /dev/kfd ]] && [[ -d /sys/class/kfd ]] || command -v rocminfo >/dev/null 2>&1; then
  GPU_KIND=amd
else
  GPU_KIND=none
fi
log "Detected GPU backend: $GPU_KIND"

if [[ "$GPU_KIND" == "nvidia" ]]; then
  if [[ -x "$CUDA_HOME/bin/nvcc" ]]; then
    log "CUDA toolkit found at $CUDA_HOME ($("$CUDA_HOME/bin/nvcc" --version | tail -1))"
  else
    log "CUDA toolkit not at $CUDA_HOME; installing pinned cuda-toolkit-12-8 (~4 GB)..."
    if [[ "$RUN_AS" == "root" ]]; then
      # NVIDIA's official Ubuntu repo via the cuda-keyring package (their documented method).
      # NVIDIA names the x86_64 repo dir "x86_64", not Debian's "amd64".
      arch=$(dpkg --print-architecture)
      [[ "$arch" == "amd64" ]] && arch=x86_64
      curl -fsSL -o /tmp/cuda-keyring.deb \
        "https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/$arch/cuda-keyring_1.1-1_all.deb"
      dpkg -i /tmp/cuda-keyring.deb
      apt-get update
      # cuda-toolkit-12-8 only (not the full cuda metapackage): nvcc + headers, no driver.
      apt-get install -y cuda-toolkit-12-8
    else
      echo "Re-run with sudo -E ./scripts/setup_host.sh to install CUDA 12.8 toolkit."
      exit 1
    fi
  fi
elif [[ "$GPU_KIND" == "amd" ]]; then
  # On native Linux the in-kernel amdgpu driver provides /dev/kfd + /dev/dri
  # and we only need the userland (rocBLAS, hipify, hipcc) from AMD's repo.
  # `amdgpu-install --usecase=rocm` installs exactly that, no driver.
  # (On WSL2 the Windows-side AMD Adrenalin driver provides /dev/kfd instead.)
  if [[ -x /opt/rocm/bin/hipcc ]]; then
    log "ROCm already installed at /opt/rocm ($(/opt/rocm/bin/hipcc --version | tail -1))"
  elif [[ "$RUN_AS" == "root" ]]; then
    log "Installing ROCm userland via amdgpu-install (~5 GB, AMD repo)..."
    # amdgpu-install adds the repo + keyring itself; pin the ROCm line so the
    # install is reproducible. Package name has the vendor's dotted build suffix
    # (e.g. amdgpu-install_7.2.4.70204-1_all.deb); override via SHIRE_ROCM_INSTALL_PKG
    # if AMD renames it.
    curl -fsSL -o /tmp/amdgpu-install.deb \
      "https://repo.radeon.com/amdgpu-install/${ROCM_VERSION}/ubuntu/noble/${ROCM_INSTALL_PKG}"
    dpkg -i /tmp/amdgpu-install.deb
    apt-get update
    if ! amdgpu-install --usecase=rocm --no-dkms -y; then
      echo "[host] amdgpu-install --usecase=rocm failed; falling back to the rocm-hip-sdk package" >&2
      apt-get install -y rocm-hip-sdk
    fi
  else
    echo "Re-run with sudo -E ./scripts/setup_host.sh to install ROCm userland."
    exit 1
  fi
  # Note: gfx1030 (RX 7900 XTX/XT) support in ROCm is community-grade;
  # setup.sh builds llama.cpp's ROCm kernels for the detected GPU itself
  # (HCC_AMDGPU_TARGET), so prebuilt-library gaps are worked around there.
else
  log "No NVIDIA/AMD GPU detected (GPU_KIND=none)."
  log "CPU-only llama.cpp is possible but will be slow; ask before relying on it."
fi

log "Host prerequisites complete."
log "Next: ./scripts/setup.sh   (installs llama.cpp + Qwen4 + venvs, then launches the stack)"