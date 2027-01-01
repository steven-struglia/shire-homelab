#!/usr/bin/env bash
# Shire one-command setup + launch for a fresh machine.
#
# Prereqs: run `sudo -E ./scripts/setup_host.sh` first (installs apt/CUDA/uv).
#
#   ./scripts/setup.sh            # install everything, then start the LLM profile
#   ./scripts/setup.sh --no-up    # install only; start later with ./scripts/shire.sh up llm
#
# What it does, in order (all idempotent, safe to re-run):
#   1. Builds llama.cpp at ~/src/llama.cpp, pinned to the same release as the
#      reference node (v1.2.0). GPU backend is auto-detected:
#        NVIDIA -> GGML_CUDA build, sm architecture auto-detected (4080=89, 5090=120)
#        AMD    -> GGML_HIP build (ROCm), GPU target auto-detected (7900 XT = gfx1030)
#   2. Downloads Qwen4-35B-A3B (UD-IQ2_XXS, both shards, sha256-verified) into
#      ~/models/unsloth/Qwen4-35B-A3B-GGUF/ (~24 GB).
#   3. Installs all Python venvs via the existing bootstrap (Open WebUI, Open
#      Terminal, Whisper, MCP tools, ComfyUI).
#   4. Starts the stack with `./scripts/shire.sh up llm` unless --no-up.
#
# Env overrides: SKIP_COMFYUI=1 to skip the ~5 GB ComfyUI/PyTorch install
#   (required on AMD: ComfyUI's installer pins CUDA PyTorch).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
UP=1
[[ "${1:-}" == "--no-up" ]] && UP=0

log()  { printf '[setup] %s\n' "$*"; }
fail() { printf '[setup] ERROR: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# 0. Sanity checks
# ---------------------------------------------------------------------------
command -v uv >/dev/null 2>&1 || [[ -x "$HOME/.local/bin/uv" ]] || \
  fail "uv missing. Run: sudo -E ./scripts/setup_host.sh"
export PATH="$HOME/.local/bin:$PATH"

python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,12) else 1)' 2>/dev/null || \
  fail "Python >= 3.12 required (gateway uses stdlib tomllib). Run setup_host.sh."

# GPU backend detection (same order as setup_host.sh)
nvidia_smi=nvidia-smi
[[ -x /usr/lib/wsl/lib/nvidia-smi ]] && nvidia_smi=/usr/lib/wsl/lib/nvidia-smi
if "$nvidia_smi" >/dev/null 2>&1; then
  GPU_KIND=nvidia
elif [[ -e /dev/kfd ]] && command -v rocminfo >/dev/null 2>&1; then
  GPU_KIND=amd
else
  fail "No usable GPU detected (no nvidia-smi, no /dev/kfd). Run setup_host.sh first. On WSL2, install the Windows-side AMD/NVIDIA driver before booting into the distro."
fi
log "GPU backend: $GPU_KIND"

# ---------------------------------------------------------------------------
# 1. llama.cpp build (pinned; CUDA or HIP backend auto-detected)
# ---------------------------------------------------------------------------
LLAMA_SRC="${LLAMA_SRC:-$HOME/src/llama.cpp}"
LLAMA_REF="${LLAMA_REF:-v1.2.0}"          # same release as the reference node

if [[ "$GPU_KIND" == "nvidia" ]]; then
  CUDA_HOME="${CUDA_HOME:-$(ls -d /usr/local/cuda-12.* 2>/dev/null | sort | tail -1)}"
  [[ -d "$CUDA_HOME" ]] || fail "No CUDA toolkit found. Run setup_host.sh first."
else
  [[ -x /opt/rocm/bin/hipcc ]] || fail "ROCm not at /opt/rocm. Run setup_host.sh first."
fi

if [[ ! -x "$LLAMA_SRC/build/bin/llama-server" ]]; then
  if [[ ! -d "$LLAMA_SRC/.git" ]]; then
    log "Cloning llama.cpp into $LLAMA_SRC..."
    git clone --depth 1 --branch "$LLAMA_REF" https://github.com/ggml-org/llama.cpp "$LLAMA_SRC"
  else
    log "llama.cpp checkout exists at $LLAMA_SRC (checking $LLAMA_REF)..."
  fi

  if [[ "$GPU_KIND" == "nvidia" ]]; then
    # Detect compute capability -> CMAKE_CUDA_ARCHITECTURES (4080=89, 5090=120, ...)
    cap=$("$nvidia_smi" --query-gpu=compute_cap --format=csv,noheader | head -1 | tr -d '.')
    case "$cap" in
      8.9)  ARCH=89 ;;
      9.0)  ARCH=90 ;;
      12.0) ARCH=120 ;;
      *)  log "Unrecognized compute capability '$cap'; building for native GPU."
          ARCH="native" ;;
    esac
    log "GPU compute capability $cap -> CMAKE_CUDA_ARCHITECTURES=$ARCH"

    cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build" \
      -DCMAKE_BUILD_TYPE=Release \
      -DGGML_CUDA=ON \
      -DCMAKE_CUDA_ARCHITECTURES="$ARCH" \
      -DCMAKE_CUDA_COMPILER="$CUDA_HOME/bin/nvcc" \
      -DLLAMA_OPENSSL=OFF \
      -DLLAMA_BUILD_TESTS=OFF \
      -DLLAMA_BUILD_EXAMPLES=OFF
  else
    # AMD/ROCm: pick the GPU target from rocminfo so community-supported parts
    # (gfx1030 = RX 7900 XT/XTX) get kernels compiled for the exact GPU.
    gpu=$(rocminfo 2>/dev/null | grep -o 'gfx[0-9]\+' | head -1 || true)
    [[ -n "$gpu" ]] || gpu=gfx1030
    log "ROCm GPU target: $gpu (GPU_TARGETS)"

    export ROCM_HOME=/opt/rocm
    export PATH="/opt/rocm/bin:$PATH"
    cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build" \
      -DCMAKE_BUILD_TYPE=Release \
      -DGGML_HIP=ON \
      -DGPU_TARGETS="$gpu" \
      -DCMAKE_HIP_COMPILER=/opt/rocm/bin/hipcc \
      -DLLAMA_OPENSSL=OFF \
      -DLLAMA_BUILD_TESTS=OFF \
      -DLLAMA_BUILD_EXAMPLES=OFF
  fi

  JOBS="${JOBS:-$(nproc)}"
  log "Building llama.cpp with -j $JOBS (this takes several minutes on first build)..."
  cmake --build "$LLAMA_SRC/build" --config Release -j "$JOBS"
  ls "$LLAMA_SRC/build/bin/llama-server" >/dev/null || fail "llama-server build failed"
else
  log "llama-server already built at $LLAMA_SRC/build/bin (skipping build)."
fi

# ---------------------------------------------------------------------------
# 2. Qwen4 weights (same pinned revision + checksums as scripts/inference/try_qwen4.sh)
# ---------------------------------------------------------------------------
STORE="$HOME/models/unsloth/Qwen4-35B-A3B-GGUF"
REV=e1bd2361e113c6445bcacb4f1f9c8b99e46a2dda
BASE="https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/$REV/UD-IQ2_XXS"
NAME=Qwen4-35B-A3B-UD-IQ2_XXS

mkdir -p "$STORE"
fetch() {
  local file=$1 sha=$2 dest="$STORE/$1"
  if [[ -f "$dest" ]]; then
    if printf '%s  %s\n' "$sha" "$dest" | sha256sum --check --status 2>/dev/null; then
      log "Model shard $file already present and verified."
      return 0
    fi
    log "Checksum mismatch for $file; re-downloading."
    rm -f "$dest" "$dest.part"
  fi
  log "Downloading $file (shards are ~12 GB and ~11 GB; resumable)..."
  # curl -C - resumes an interrupted .part transfer; --fail retries transient errors.
  curl --fail --location --retry 5 --retry-delay 5 -C - --output "$dest.part" "$BASE/$file"
  printf '%s  %s\n' "$sha" "$dest.part" | sha256sum --check --status || {
    rm -f "$dest.part"
    fail "Checksum failed for $file. Delete $dest.part and re-run."
  }
  mv -- "$dest.part" "$dest"
}
fetch "$NAME-00001-of-00002.gguf" ec9685f94d5e0340e5a13c1064d6aaaf0b595fc7720ac4c2bc808fc5a5d5fa80
fetch "$NAME-00002-of-00002.gguf" 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4

# ---------------------------------------------------------------------------
# 3. Python venvs (existing idempotent bootstrap)
# ---------------------------------------------------------------------------
log "Bootstrapping venvs (Open WebUI, Open Terminal, Whisper, MCP tools)..."
"$REPO/scripts/open-webui/install_open_webui.sh"
"$REPO/scripts/open-webui/install_open_terminal.sh"
"$REPO/scripts/media/install_whisper.sh"
"$REPO/scripts/media/install_tools.sh"

if [[ "${SKIP_COMFYUI:-0}" == "1" || "$GPU_KIND" != "nvidia" ]]; then
  if [[ "$GPU_KIND" == "nvidia" ]]; then
    log "SKIP_COMFYUI=1: skipping ComfyUI install."
  else
    log "GPU is AMD: skipping ComfyUI (its installer pins CUDA PyTorch). Set up manually later if needed."
  fi
else
  log "Installing ComfyUI + CUDA PyTorch (~5 GB; set SKIP_COMFYUI=1 to skip)..."
  "$REPO/scripts/media/install_comfyui.sh"
fi

# ---------------------------------------------------------------------------
# 4. Launch
# ---------------------------------------------------------------------------
if (( UP )); then
  log "Starting the LLM profile (qwen4 + router + MCP servers + open-webui)..."
  "$REPO/scripts/shire.sh" up llm
  log "Done. Open http://127.0.0.1:8080 and create the first account (it becomes Admin)."
else
  log "Install complete. Start later with: ./scripts/shire.sh up llm"
fi