#!/usr/bin/env bash
# Resumable download of Agnes-3.1-Flash GGUF into ~/models/Preyazz/Agnes-3.1-Flash-GGUF/ (outside Git).
# Usage:
#   ./scripts/inference/download_agnes.sh
#   QUANT=Q4_K_M ./scripts/inference/download_agnes.sh
set -euo pipefail

REPO_ID="${REPO_ID:-Preyazz/Agnes-3.1-Flash-GGUF}"
QUANT="${QUANT:-IQ4_XS}"
FILE="Agnes-3.1-Flash-${QUANT}.gguf"
DEST_DIR="${DEST_DIR:-$HOME/models/$REPO_ID}"
DEST_FILE="$DEST_DIR/$FILE"
URL="https://huggingface.co/${REPO_ID}/resolve/main/${FILE}"

mkdir -p "$DEST_DIR"
echo "Downloading $FILE from $REPO_ID -> $DEST_FILE (resumable)"
if command -v hf >/dev/null 2>&1; then
  hf download "$REPO_ID" "$FILE" --local-dir "$DEST_DIR"
else
  curl -fL --retry 5 --retry-delay 5 -C - -o "$DEST_FILE" "$URL"
fi
ls -lh "$DEST_FILE"
