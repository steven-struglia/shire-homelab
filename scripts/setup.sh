#!/usr/bin/env bash
# Shire one-command setup + launch for a fresh machine.
#
# Prereqs: run `sudo ./scripts/setup_host.sh` first (installs apt deps, GPU toolkit, uv, Python 3.12).
#
#   ./scripts/setup.sh            # install everything, then start the LLM profile
#   ./scripts/setup.sh --no-up    # install only; start later with ./scripts/shire.sh up llm
#
# What it does, in order (all idempotent, safe to re-run):
#   1. Builds llama.cpp at ~/src/llama.cpp, pinned to the same release as the
#      reference node (v1.2.0). GPU backend is auto-detected:
#        NVIDIA -> GGML_CUDA build, sm architecture auto-detected (4080=89, 5090=120)
#        AMD    -> GGML_HIP build (ROCm), GPU target auto-detected (7900 XT/XTX = gfx1100)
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
export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
# shellcheck source=lib/os_and_user.sh
source "$REPO/scripts/lib/os_and_user.sh"
# shellcheck source=lib/cuda_helpers.sh
source "$REPO/scripts/lib/cuda_helpers.sh"
# shellcheck source=lib/rocm_helpers.sh
source "$REPO/scripts/lib/rocm_helpers.sh"
# shellcheck source=gateway/gateway_python.sh
source "$REPO/scripts/gateway/gateway_python.sh"

UV_BIN="$(shire_find_uv "$HOME" || true)"
[[ -n "$UV_BIN" ]] || fail "uv missing. Run: sudo ./scripts/setup_host.sh"

if ! "$UV_BIN" python find --managed-python 3.12 >/dev/null 2>&1; then
  log "Installing uv-managed Python 3.12..."
  "$UV_BIN" python install 3.12
fi
GATEWAY_PY="$(gateway_python || true)"
[[ -n "$GATEWAY_PY" ]] || fail "Python 3.12+ required. Run: sudo ./scripts/setup_host.sh"
export SHIRE_GATEWAY_PYTHON="$GATEWAY_PY"
log "Gateway Python: $GATEWAY_PY"

GPU_KIND="$(shire_detect_gpu_backend)"
[[ "$GPU_KIND" != "none" ]] || fail "No usable GPU detected (no nvidia-smi, no /dev/kfd). Run: sudo ./scripts/setup_host.sh"
log "GPU backend: $GPU_KIND"

# ---------------------------------------------------------------------------
# 1. llama.cpp build (pinned; CUDA or HIP backend auto-detected)
# ---------------------------------------------------------------------------
LLAMA_SRC="${LLAMA_SRC:-$HOME/src/llama.cpp}"
LLAMA_REF="${LLAMA_REF:-v1.2.0}"          # same release as the reference node

if [[ "$GPU_KIND" == "nvidia" ]]; then
  CUDA_HOME="$(shire_find_cuda_home || true)"
  [[ -n "$CUDA_HOME" ]] || fail "No CUDA toolkit found. Run: sudo ./scripts/setup_host.sh"
  log "Using CUDA toolkit: $CUDA_HOME"
else
  ROCM_HOME="$(shire_find_rocm_home || true)"
  [[ -n "$ROCM_HOME" ]] || fail "ROCm not found under /opt/rocm. Run: sudo ./scripts/setup_host.sh"
  HIP_COMPILER="$(shire_find_hip_compiler "$ROCM_HOME" || true)"
  [[ -n "$HIP_COMPILER" ]] || fail "No HIP compiler found in $ROCM_HOME. Re-run: sudo ./scripts/setup_host.sh"
  log "Using ROCm: $ROCM_HOME (compiler: $HIP_COMPILER)"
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
    nvidia_smi=nvidia-smi
    [[ -x /usr/lib/wsl/lib/nvidia-smi ]] && nvidia_smi=/usr/lib/wsl/lib/nvidia-smi
    cap=$("$nvidia_smi" --query-gpu=compute_cap --format=csv,noheader | head -1)
    ARCH="$(shire_parse_cuda_arch "$cap")"
    log "GPU compute capability '${cap}' -> CMAKE_CUDA_ARCHITECTURES=$ARCH"

    cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build" \
      -DCMAKE_BUILD_TYPE=Release \
      -DGGML_CUDA=ON \
      -DCMAKE_CUDA_ARCHITECTURES="$ARCH" \
      -DCMAKE_CUDA_COMPILER="$CUDA_HOME/bin/nvcc" \
      -DLLAMA_OPENSSL=OFF \
      -DLLAMA_BUILD_TESTS=OFF \
      -DLLAMA_BUILD_EXAMPLES=OFF
  else
    # AMD/ROCm: detect GPU ISA target (e.g. gfx1100 for RX 7900 XT/XTX).
    gpu="$(shire_detect_rocm_gfx_target "$ROCM_HOME")"
    log "ROCm GPU target: $gpu (GPU_TARGETS)"

    export ROCM_HOME
    export ROCM_PATH="$ROCM_HOME"
    export HIP_PATH="$ROCM_HOME"
    export PATH="$ROCM_HOME/bin:$ROCM_HOME/lib/llvm/bin:$PATH"
    cmake -S "$LLAMA_SRC" -B "$LLAMA_SRC/build" \
      -DCMAKE_BUILD_TYPE=Release \
      -DGGML_HIP=ON \
      -DGPU_TARGETS="$gpu" \
      -DCMAKE_PREFIX_PATH="$ROCM_HOME" \
      -DCMAKE_HIP_COMPILER="$HIP_COMPILER" \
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