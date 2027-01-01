#!/usr/bin/env bash
# Install (or update) ComfyUI into ~/.local/share/homelab-comfyui outside Git.
# Uses uv + Python 3.12 with CUDA PyTorch for the RTX 4080.
# Usage: ./scripts/media/install_comfyui.sh [--upgrade]
set -euo pipefail

APP_HOME="${COMFYUI_HOME:-$HOME/.local/share/homelab-comfyui}"
SRC_DIR="$APP_HOME/ComfyUI"
VENV_DIR="$APP_HOME/venv"
MODELS_DIR="${COMFYUI_MODELS_DIR:-$HOME/models/comfyui}"
PY_VER="${COMFYUI_PYTHON:-3.12}"

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
command -v uv >/dev/null 2>&1 || { echo "uv not found in PATH" >&2; exit 1; }
command -v git >/dev/null 2>&1 || { echo "git not found in PATH" >&2; exit 1; }

mkdir -p "$APP_HOME" "$MODELS_DIR/checkpoints" "$MODELS_DIR/loras" "$MODELS_DIR/vae" "$MODELS_DIR/clip"

if [[ ! -d "$SRC_DIR/.git" ]]; then
  echo "Cloning ComfyUI into $SRC_DIR..."
  git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git "$SRC_DIR"
elif [[ "${1:-}" == "--upgrade" ]]; then
  echo "Updating ComfyUI in $SRC_DIR..."
  git -C "$SRC_DIR" pull --ff-only
fi

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating Python $PY_VER venv at $VENV_DIR..."
  uv venv --managed-python --python "$PY_VER" "$VENV_DIR"
fi

echo "Installing PyTorch (CUDA 12.6) + ComfyUI requirements..."
uv pip install --python "$VENV_DIR/bin/python" \
  torch torchvision torchaudio \
  --index-url https://download.pytorch.org/whl/cu126

uv pip install --python "$VENV_DIR/bin/python" -r "$SRC_DIR/requirements.txt"

# Point ComfyUI at ~/models/comfyui so weights stay outside both Git and the app dir
cat > "$APP_HOME/extra_model_paths.yaml" <<EOF
homelab:
  base_path: $MODELS_DIR
  checkpoints: checkpoints
  loras: loras
  vae: vae
  clip: clip
EOF

"$VENV_DIR/bin/python" -c "import torch; print('torch:', torch.__version__, 'cuda:', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none')"
echo "Installed ComfyUI at $SRC_DIR (models dir: $MODELS_DIR)"
