#!/usr/bin/env bash
# Isolated Qwen4 128k trial. Does not change the existing llama.cpp router or Pi config.
set -euo pipefail

server="$HOME/src/llama.cpp/build/bin/llama-server"
store="$HOME/models/unsloth/Qwen4-35B-A3B-GGUF"
revision=e1bd2361e113c6445bcacb4f1f9c8b99e46a2dda
base="https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/$revision/UD-IQ2_XXS"
name=Qwen4-35B-A3B-UD-IQ2_XXS

# systemd user services don't inherit the interactive WSL GPU tools path.
# AMD hosts have no nvidia-smi: skip the guard (rocm-smi's output format
# varies across ROCm releases, so don't guess it).
nvidia_smi=nvidia-smi
if [[ -x /usr/lib/wsl/lib/nvidia-smi ]]; then
  nvidia_smi=/usr/lib/wsl/lib/nvidia-smi
fi

check_vram() {
  if ! "$nvidia_smi" >/dev/null 2>&1; then
    printf '[warn] No NVIDIA VRAM probe on this host; starting without the free-VRAM guard.\n'
    return 0
  fi
  local free_mib
  free_mib=$("$nvidia_smi" --query-gpu=memory.free --format=csv,noheader,nounits)
  if (( free_mib < 13824 )); then
    printf 'Only %s MiB VRAM free; this trial requires at least 13824 MiB before loading.\n' "$free_mib" >&2
    printf 'Stop the existing model server when idle and close other GPU-heavy apps, then retry.\n' >&2
    exit 1
  fi
}

fetch() {
  local file=$1 sha=$2 dest="$store/$1"
  if [[ ! -f "$dest" ]]; then
    curl --fail --location --retry 3 --continue-at - --output "$dest.part" "$base/$file"
    printf '%s  %s\n' "$sha" "$dest.part" | sha256sum --check --status || {
      printf 'Checksum failed. Remove %s and retry.\n' "$dest.part" >&2
      exit 1
    }
    mv -- "$dest.part" "$dest"
  else
    printf '%s  %s\n' "$sha" "$dest" | sha256sum --check
  fi
}

[[ -x "$server" ]] || { printf 'llama-server not found: %s\n' "$server" >&2; exit 1; }
check_vram
mkdir -p -- "$store"
fetch "$name-00001-of-00002.gguf" ec9685f94d5e0340e5a13c1064d6aaaf0b595fc7720ac4c2bc808fc5a5d5fa80
fetch "$name-00002-of-00002.gguf" 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4
check_vram

"$server" --version
printf 'Qwen4 trial: http://127.0.0.1:9932 (Ctrl+C to stop)\n'
exec "$server" --model "$store/$name-00001-of-00002.gguf" --alias qwen4-local \
  --host 127.0.0.1 --port 9932 --ctx-size 131072 --parallel 1 \
  --n-gpu-layers all --fit off --flash-attn on --jinja \
  --lazy-mode auto --cache-type-k q8_0 --cache-type-v q8_0
