# Homelab Model & Workload Manifest

Canonical record of local models and GPU workloads across homelab nodes. Model weights stay outside Git under `~/models/`.

## Current Single-Node Setup — RTX 4080 (16 GB VRAM, WSL2)

| Field | Value |
|---|---|
| **Model** | Qwen4-35B-A3B (MoE, 3B active) |
| **Artifact repo** | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-IQ2_XXS`, 2 shards) |
| **Local path** | `~/models/unsloth/Qwen4-35B-A3B-GGUF/` |
| **Engine** | `llama.cpp` CUDA (`--flash-attn on --jinja --cache-type-k q4_0 --cache-type-v q4_0`) |
| **Launcher** | `scripts/inference/start_qwen4_webui.sh` (`127.0.0.1:9932`, alias `qwen4-local`) |
| **Context / VRAM** | 128k (`131072`) at `q4_0` KV cache (~12.1 GiB used alongside Windows desktop) |
| **Measured baseline** | ~2,956 tok/s prefill, ~91 tok/s generation; 5/5 on `benchmarks/eval_tool_calling.py` |

## Target Two-Node Cluster (Once Mac Studio Arrives)

### Node 1 — Mac Studio (128 GB Unified Memory): Always-On LLM Hub
Runs Open WebUI, `homelab-router`, Notion MCP, Open Terminal (`agy acp`), and all local LLMs on **MLX / Splash**:

| Role (`routes.toml`) | Target Model | Est. Weight Budget | Purpose |
|---|---|---:|---|
| `homelab/general` | Qwen4 Q4 | ~36 GB | Notion MCP tool calling, client check-ins, coding, reasoning |
| `homelab/creative` | Muse Glimmer Q8 | ~33 GB | Marketing copy, Instagram hooks/scripts, high-fluency writing |
| `homelab/review` | LegoReview Q6 | ~29 GB | Independent code/architecture review and critique |
| `homelab/fast` | Qwen4 Q4 (or small MLX) | Shared / fast | Low-latency daily Q&A and web search |
| *(candidate)* | Agnes 3.1 Flash (`Q4_K_M` / MLX 4-bit) | ~38.7 GB (incl. 11.3 GB lookup table) | Coding-focused Qwen4-35B derivative; benchmark next to Qwen4 Q4 & Glimmer 1.5 |

*(Note: macOS defaults Metal wired memory to ~75% / ~96 GB; keep 2 models hot + lazy-load the 3rd from NVMe, or raise `iogpu.wired_limit_mb`.)*

### Node 2 — RTX 4080 PC (16 GB VRAM): Media, Diffusion & Render Accelerator
Once LLMs move to the Mac Studio, the 4080 focuses on CUDA Tensor Core & OptiX RT Core workloads over Tailscale:

| Service | Engine / Tool | Purpose |
|---|---|---|
| **Image Generation** | ComfyUI (Flux / SDXL, `:8188`) | Native Open WebUI image gen (`COMFYUI_BASE_URL`) for Manny's marketing/thumbnails |
| **3D Rendering** | Blender Cycles + **Flamenco** (OptiX) | Remote GPU render worker for Manny's Blender projects on his MacBook |
| **Audio Transcription** | CUDA `faster-whisper` (OpenAI STT API) | Fast transcription of coaching voice notes & Reels videos |
| **ML Research** | PyTorch / Triton / LoRA | CUDA kernel experiments & fine-tuning without disturbing chat |
