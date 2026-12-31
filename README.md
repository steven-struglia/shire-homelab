# homelab

Infrastructure-as-code for a self-hosted, multi-node AI homelab: heterogeneous inference servers, model presets, Open WebUI, MCP connectors, agent extensions, and serving benchmarks.

*(Quant finance and ML research workloads live separately in `../quant-moe`.)*

## Heterogeneous Cluster Architecture

Everything in this repo is designed around a **single engine-agnostic contract: OpenAI-compatible `/v1` endpoints** so different hardware nodes can run whichever inference engine fits them best:

```text
Clients (Pi CLI, Open WebUI, Open WebUI Tether on macOS)
                │
       Open WebUI / Gateway  (Web Search, Notion MCP, Assistants, Auth)
                │   (OpenAI-compatible /v1 over localhost or Tailscale)
        ┌───────┴───────────────────────────┐
        ▼                                   ▼
RTX 4080 Node (Ubuntu/WSL2, 16 GB)    Mac Studio Node (128 GB Unified, planned)
  • CUDA llama.cpp (today)              • MLX (mlx_lm.server / Splash) — preferred
                                        • or llama.cpp Metal / other /v1 engines
```

- **Current node:** Ubuntu 24.04 (WSL2), NVIDIA RTX 4080 (16 GB VRAM), AMD Ryzen 7 7700X, 32 GB DDR5 RAM.
- **Planned node:** Mac Studio (128 GB unified memory) — see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md).

## Repository Layout

```text
homelab/
├── configs/
│   ├── backends/
│   │   └── llama/          # llama.cpp presets (RTX 4080); add mlx/ or splash/ for macOS
│   ├── models/             # Model manifest (quantization, VRAM budgets)
│   ├── open-webui/         # Declarative backends, web search, Notion MCP, assistant presets
│   └── router/             # Role-to-backend routing table (routes.toml)
├── gateway/                # Zero-dependency OpenAI /v1 role router (router.py)
├── scripts/
│   ├── gateway/            # Router launcher (start_router.sh)
│   ├── inference/          # Local inference launchers (llama.cpp today; MLX/Splash later)
│   └── open-webui/         # Open WebUI install, launch, and assistant sync scripts
├── extensions/             # Pi harness extensions (autostart, TPS metrics)
├── tools/                  # Request capture / proxy diagnostics
├── benchmarks/             # Throughput, context/VRAM scaling, and tool-calling evals
├── docs/                   # Cluster bootstrap runbook, environment & baseline notes
└── cuda/                   # GPU/CUDA sanity checks
```

## Quick Start

### 1. Local Inference Node (RTX 4080)

- **Qwen4-35B-A3B (`:9932`, 128k ctx, `q4_0` KV cache for shared desktop use):**
  ```bash
  ./scripts/inference/start_qwen4_webui.sh
  ```
- **Qwen3.5-9B (`llama serve` router on `:9931`):**
  ```bash
  ./scripts/inference/start_server.sh
  ```
- **Pi CLI on local Qwen4 (auto-starts server when needed):**
  ```bash
  ./scripts/inference/qwen4.sh
  ```

### 2. Role-Based Model Router (`:9900/v1`)

Maps logical task roles (`homelab/general`, `homelab/creative`, `homelab/review`, `homelab/fast`) to physical backends across heterogeneous engines (`configs/router/routes.toml`, zero external dependencies):

```bash
./scripts/gateway/start_router.sh
```

### 3. Self-Hosted Open WebUI (Web Search + Notion MCP + Assistants + Antigravity ACP)

Runs in an isolated `uv` virtualenv outside Git (`~/.local/share/homelab-open-webui/`), with DuckDuckGo web search, Notion MCP (OAuth 2.1), and optional **Open Terminal** (`agy acp`) to expose your Google AI Pro/Ultra `antigravity/*` models natively inside Open WebUI:

```bash
./scripts/open-webui/install_open_webui.sh          # one-time Open WebUI install
./scripts/open-webui/install_open_terminal.sh       # optional: one-time Open Terminal install (for agy acp)
./scripts/open-webui/start_open_terminal.sh         # serves Open Terminal on http://127.0.0.1:8001
./scripts/open-webui/start_open_webui.sh            # serves Open WebUI on http://127.0.0.1:8080
./scripts/open-webui/sync_open_webui_assistants.py  # syncs configs/open-webui/assistants.json
```

### 3. Serving & Tool-Calling Benchmarks

- **Tool-calling reliability baseline (Notion + web search + write guardrail):**
  ```bash
  ./benchmarks/eval_tool_calling.py
  ```
  *RTX 4080 baseline (`qwen4-local`): 5/5 passed (`0.78s–2.77s`/case).*
- **Throughput & context scaling:** `benchmarks/run_llama_bench.sh`, `benchmarks/measure_context.sh`, and [docs/corrected-baseline-metrics.md](docs/corrected-baseline-metrics.md).

## Security & Git Hygiene

- Model weights (`*.gguf`, `*.safetensors`), virtualenvs, Open WebUI SQLite data (`~/.local/share/homelab-open-webui/`), and secrets (`~/.config/homelab/`) stay out of Git.
- Local inference servers bind strictly to `127.0.0.1`; remote access runs over private **Tailscale Serve** HTTPS (see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md)).
