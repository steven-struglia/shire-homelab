# homelab

Personal AI systems engineering homelab for hands-on LLM inference experiments, self-hosted agent infrastructure, and quantitative finance backtesting.

## Hardware

- **Current host:** Ubuntu 24.04 (WSL2), NVIDIA RTX 4080 (16 GB VRAM), AMD Ryzen 7 7700X, 32 GB DDR5 RAM.
- **Planned host:** Mac Studio (128 GB unified memory) — all configs and launchers are structured as portable infrastructure-as-code (see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md)).

## Repository Layout

```text
homelab/
├── configs/
│   ├── llama/          # llama.cpp router presets (Qwen3.5-9B, 128k ctx)
│   └── open-webui/     # Declarative Open WebUI config (backends, web search, Notion MCP, assistants)
├── scripts/            # Short launchers for llama.cpp, Qwen4, Open WebUI, and assistant syncing
├── benchmarks/         # Inference throughput, context/VRAM scaling, and tool-calling evals
├── evaluations/        # Agent evaluation suites and fixtures (CS336, quant leakage)
├── docs/               # Engineering notes, baseline reviews, and Mac Studio bootstrap runbook
├── quant-moe/          # Quantitative finance backtesting harness (HMM regime filter, ablations)
├── cuda/               # Small CUDA sanity checks
└── tools/              # Request capture / proxy diagnostics for Pi
```

## Quick Start

### 1. Local LLM Inference (`llama.cpp`)

- **Qwen3.5-9B (`llama serve` router on `:9931`):**
  ```bash
  ./scripts/start_server.sh
  ```
- **Qwen4-35B-A3B (`llama-server` on `:9932`, 128k ctx with `q4_0` KV cache for shared desktop use):**
  ```bash
  ./scripts/start_qwen4_webui.sh
  ```
- **Pi CLI on local Qwen4 (auto-starts server when needed):**
  ```bash
  ./scripts/qwen4.sh
  ```

### 2. Self-Hosted Open WebUI Stack (Web Search + Notion MCP + Assistants)

Open WebUI runs in an isolated `uv` virtualenv outside Git (`~/.local/share/homelab-open-webui/`), wired to local OpenAI-compatible `/v1` endpoints with DuckDuckGo web search and Notion MCP (OAuth 2.1):

```bash
./scripts/install_open_webui.sh          # one-time install into ~/.local/share/homelab-open-webui/venv
./scripts/start_open_webui.sh            # serves on http://127.0.0.1:8080 (CPU embeddings, 0 VRAM)
./scripts/sync_open_webui_assistants.py  # syncs configs/open-webui/assistants.json into Open WebUI
```

### 3. Benchmarks

- **Tool-calling reliability baseline (Notion + web search + write guardrail):**
  ```bash
  ./benchmarks/eval_tool_calling.py
  ```
  *RTX 4080 baseline (`qwen4-local`): 5/5 passed (`0.78s–2.77s`/case).*
- **Inference throughput & context scaling:** see `benchmarks/run_llama_bench.sh`, `benchmarks/measure_context.sh`, and [docs/corrected-baseline-metrics.md](docs/corrected-baseline-metrics.md).

### 4. Quant Finance Backtesting (`quant-moe/`)

Walk-forward backtesting harness and strategy ablations (see `quant-moe/README.md` and `quant-moe/data/strategies/INVENTORY.md`):

```bash
cd quant-moe
.venv/bin/python scripts/ablation_wf.py
```

## Security & Git Hygiene

- Model weights (`*.gguf`), market data (`quant-moe/data/market_data/`), HMM fit caches (`quant-moe/data/cache/`), virtualenvs, and secrets (`~/.config/homelab/`) are kept out of Git.
- Local inference servers bind strictly to `127.0.0.1`; remote/LAN access to Open WebUI is intended to run over private **Tailscale Serve** HTTPS (see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md)).
