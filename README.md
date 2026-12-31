![Shire](docs/assets/shire.png)

# shire

Infrastructure-as-code for **Shire**, a self-hosted, multi-node AI homelab: heterogeneous inference servers, role-based model routing, Open WebUI, MCP connectors (Notion), Antigravity ACP (`agy acp`), UI plugins, and serving benchmarks.

*(Quant finance and ML research workloads live separately in `../quant-moe`.)*

## Heterogeneous Cluster Architecture

All local inference nodes speak a **single engine-agnostic contract: OpenAI-compatible `/v1`**, while frontier models (Google AI Pro/Ultra) plug into Open WebUI natively via **Open Terminal (`agy acp`)**:

```text
Clients (Open WebUI, Open WebUI Tether on macOS, Pi CLI)
                │
       Open WebUI (:8080)  — Web Search, Notion MCP, Assistants, 0-token Context/TPS Display
        ┌───────┴─────────────────────────────┬───────────────────────────────┐
        ▼                                     ▼                               ▼
homelab-router (:9900/v1)            Open Terminal (:8001)           RTX 4080 Media Node (WSL2, 16 GB)
  homelab/{auto,general,             agy acp (antigravity/* only)     • ComfyUI (:8188, Flux.1-schnell)
           creative,review,fast}     + homelab-workers-mcp (:9901)    • Whisper STT (:8002/v1)
        │                                                             • Blender Cycles (OptiX/Flamenco)
        ▼                                                             • PyTorch / LoRA experiments
Mac Studio LLM Hub (128 GB, planned)                                  *(hosts Qwen4 until Mac Studio arrives)*
  • MLX (mlx_lm.server / Splash)
  • Qwen4 Q4 / Muse Glimmer Q8 / LegoReview Q6
```

- **Current node:** Ubuntu 24.04 (WSL2), NVIDIA RTX 4080 (16 GB VRAM), AMD Ryzen 7 7700X, 32 GB DDR5 RAM.
- **Planned node:** Mac Studio (128 GB unified memory) — see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md) and [configs/models/manifest.md](configs/models/manifest.md).

## Repository Layout

```text
shire/
├── configs/
│   ├── comfyui/            # Flux.1-schnell 4-step API workflow for Open WebUI
│   ├── models/             # Model manifest (RTX 4080 + Mac Studio 128 GB two-node split)
│   ├── open-webui/         # Declarative backends, web search, Notion MCP, assistants, UI filters
│   │   └── functions/      # Open WebUI Filter plugins (usage_display.py — 0-token ctx/tok/s bar)
│   └── router/             # Role-to-backend routing table & homelab/auto config (routes.toml)
├── gateway/                # OpenAI /v1 role router, Local Workers MCP, & Whisper STT server
├── scripts/
│   ├── shire.sh            # One-command stack supervisor (up llm|media, down, status, logs)
│   ├── gateway/            # Router & Local Workers MCP launchers
│   ├── inference/          # Local LLM launchers (Qwen4 on CUDA today; MLX/Splash later)
│   ├── media/              # ComfyUI (Flux.1-schnell) + Whisper STT install & launch scripts
│   └── open-webui/         # Open WebUI, Open Terminal, assistant sync, and function sync scripts
├── extensions/             # Pi harness extensions (autostart, TPS metrics)
├── tools/                  # Request capture / proxy diagnostics
├── benchmarks/             # Throughput, context/VRAM scaling, routing, and tool-calling evals
├── docs/                   # Mac Studio bootstrap runbook, environment & baseline notes
└── cuda/                   # GPU/CUDA sanity checks
```

## Quick Start

### One-Command Stack Launcher

```bash
./scripts/shire.sh up llm        # qwen4 + router + workers-mcp + open-terminal + whisper + open-webui
./scripts/shire.sh up media      # stops qwen4, starts comfyui + router + workers-mcp + open-terminal + whisper + open-webui
./scripts/shire.sh status        # live health & PID table for all services
./scripts/shire.sh down          # stop all managed services
```

### 1. Local Inference Node (RTX 4080 — Qwen4 Standard)

- **Qwen4-35B-A3B (`:9932`, 128k ctx, `q4_0` KV cache, ~2,956 tok/s prefill / ~91 tok/s gen):**
  ```bash
  ./scripts/inference/start_qwen4_webui.sh
  ```
- **Pi CLI on local Qwen4 (auto-starts server when needed):**
  ```bash
  ./scripts/inference/qwen4.sh
  ```

### 2. Role-Based Model Router (`:9900/v1`) & Local Worker Subagent MCP (`:9901/mcp`)

Maps logical task roles (`homelab/auto`, `homelab/general`, `homelab/creative`, `homelab/review`, `homelab/fast`) to physical backends (`configs/router/routes.toml`), and exposes them as MCP subagent tools (`list_local_roles`, `delegate_local`, `parallel_local`) so Antigravity (`gemini-4-neon` / `claude-opus-5-5`) can orchestrate your local models:

```bash
./scripts/gateway/start_router.sh
./scripts/gateway/start_workers_mcp.sh
```

### 3. Open WebUI + Open Terminal (`agy acp`)

Runs in isolated `uv` virtualenvs outside Git (`~/.local/share/homelab-open-webui/` and `~/.local/share/homelab-open-terminal/`), with DuckDuckGo web search on by default, Notion MCP (OAuth 2.1), Antigravity-only ACP (`OPEN_TERMINAL_AGENTS=antigravity`), and a 0-token context/tok/s UI display:

```bash
# One-time installs
./scripts/open-webui/install_open_webui.sh
./scripts/open-webui/install_open_terminal.sh

# Start services
./scripts/open-webui/start_open_terminal.sh         # http://127.0.0.1:8001 (antigravity/* only)
./scripts/open-webui/start_open_webui.sh            # http://127.0.0.1:8080 (CPU embeddings, 0 VRAM)

# Sync declarative assistants, UI filters, & ComfyUI image connection into Open WebUI
./scripts/open-webui/sync_open_webui_assistants.py  # configs/open-webui/assistants.json
./scripts/open-webui/sync_open_webui_functions.py   # configs/open-webui/functions/*.py
./scripts/open-webui/sync_open_webui_images.py      # configs/open-webui/images.json (Flux.1-schnell)
```

### 4. Media & Diffusion Accelerator (RTX 4080 — ComfyUI + Whisper STT)

- **ComfyUI + Flux.1-schnell FP8 (`:8188`, wired into Open WebUI Images → ComfyUI with `configs/comfyui/flux1_schnell_api.json`):**
  ```bash
  ./scripts/media/install_comfyui.sh
  ./scripts/media/download_flux_schnell.sh   # ~17.2 GB into ~/models/comfyui/checkpoints/
  ./scripts/media/start_comfyui.sh           # http://127.0.0.1:8188
  ```
- **Whisper STT (`:8002/v1`, OpenAI-compatible `/v1/audio/transcriptions`, defaults to CPU `int8` = 0 VRAM or `WHISPER_DEVICE=cuda`):**
  ```bash
  ./scripts/media/install_whisper.sh
  ./scripts/media/start_whisper.sh           # http://127.0.0.1:8002/v1
  ```

### 5. Benchmarks

- **Tool-calling reliability baseline (Notion + web search + write guardrail):**
  ```bash
  ./benchmarks/eval_tool_calling.py
  ```
  *RTX 4080 baseline (`qwen4-local` & `homelab/general`): **5/5 passed** (`0.78s–2.77s`/case).*
- **Prompt routing accuracy (`homelab/auto`):**
  ```bash
  ./benchmarks/eval_routing.py
  ```
  *Tier-1 rules baseline: **12/12 passed**.*
- **Throughput & context scaling:** `benchmarks/run_llama_bench.sh`, `benchmarks/measure_context.sh`, and [docs/corrected-baseline-metrics.md](docs/corrected-baseline-metrics.md).

## Security & Git Hygiene

- Model weights (`*.gguf`, `*.safetensors`), virtualenvs, Open WebUI SQLite data (`~/.local/share/homelab-open-webui/`), and secrets (`~/.config/homelab/`) stay out of Git.
- Local inference servers, router, and Open Terminal bind strictly to `127.0.0.1`; remote access for MacBook/Tether runs over private **Tailscale Serve** HTTPS (see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md)).
