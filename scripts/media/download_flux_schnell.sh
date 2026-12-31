#!/usr/bin/env bash
# Resumable download of the official Comfy-Org Flux.1-schnell FP8 all-in-one
# checkpoint (~17.2 GB, Apache 2.0) into ~/models/comfyui/checkpoints/.
# Usage: ./scripts/media/download_flux_schnell.sh
set -euo pipefail

MODELS_DIR="${COMFYUI_MODELS_DIR:-$HOME/models/comfyui}"
DEST="$MODELS_DIR/checkpoints/flux1-schnell-fp8.safetensors"
URL="https://huggingface.co/Comfy-Org/flux1-schnell/resolve/main/flux1-schnell-fp8.safetensors"

mkdir -p "$(dirname "$DEST")"
echo "Downloading Flux.1-schnell FP8 (~17.2 GB) -> $DEST"
curl --fail --location --retry 5 --continue-at - -o "$DEST" "$URL"
ls -lh "$DEST"
