#!/usr/bin/env bash
# Reproducible llama.cpp CUDA build for the RTX 4080 (sm_89).
# Source checkout lives outside this repo at ~/src/llama.cpp.
set -euo pipefail

SRC="${LLAMA_SRC:-$HOME/src/llama.cpp}"
REF="${LLAMA_REF:-v1.2.0}"            # pinned upstream release
CUDA_HOME="${CUDA_HOME:-/usr/local/cuda-12.6}"
JOBS="${JOBS:-6}"                     # WSL has ~15 GiB RAM; nvcc jobs can use 1-2 GiB each

export PATH="$CUDA_HOME/bin:$PATH"

cd "$SRC"
echo "llama.cpp $(git describe --tags) @ $(git rev-parse HEAD)"
[[ "$(git describe --tags)" == "$REF" ]] || { echo "checkout is not $REF" >&2; exit 1; }
nvcc --version | tail -1

cmake -S . -B build \
  -DCMAKE_BUILD_TYPE=Release \
  -DGGML_CUDA=ON \
  -DCMAKE_CUDA_ARCHITECTURES=89 \
  -DCMAKE_CUDA_COMPILER="$CUDA_HOME/bin/nvcc" \
  -DLLAMA_OPENSSL=OFF \
  -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=OFF
# LLAMA_OPENSSL=OFF: no HTTPS client in the server, so it cannot download models.
#   We fetch GGUFs ourselves (explicit, checksummed, one canonical location).
# LLAMA_SUBPROCESS defaults ON on Linux; router mode (`llama serve`) needs it.

time cmake --build build --config Release -j "$JOBS"

ls -l build/bin/{llama,llama-server,llama-cli,llama-bench} 2>/dev/null || ls build/bin
