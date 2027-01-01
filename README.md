![Shire](docs/assets/shire.png)

# Shire

Infrastructure-as-code for **Shire**, a self-hosted, multi-node AI homelab built around heterogeneous inference servers, role-based model routing, local Streamable HTTP MCP servers, frontier-to-local agent orchestration, declarative Open WebUI & Antigravity configuration, media/audio pipelines, and reproducible serving benchmarks.


---

## Heterogeneous Cluster Architecture

All local inference nodes speak a **single engine-agnostic contract: OpenAI-compatible `/v1`**, while frontier models (Google AI Pro/Ultra) plug into Open WebUI natively via **Open Terminal (`agy acp`)** and delegate bounded work back to local models over MCP:

```text
Clients (Open WebUI, Open WebUI Tether on macOS, Antigravity CLI, Pi CLI)
                │
       Open WebUI (:8080)  — Web Search, Persistent Memory, Notion OAuth MCP,
                             Assistants, Slash Prompts, 0-token Context/TPS Bar
        ┌───────┴─────────────────────────────┬───────────────────────────────┐
        ▼                                     ▼                               ▼
homelab-router (:9900/v1)            Open Terminal (:8001)           RTX 4080 Media Node (WSL2, 16 GB)
  homelab/{auto,general,             agy acp (antigravity/* only)     • ComfyUI (:8188, Flux.1-schnell)
           creative,review,fast}     + Local MCP Suite (:9901–:9904)  • Whisper STT (:8002/v1)
  (circuit breaker + telemetry)        • workers-mcp   (:9901)        • Blender Cycles (OptiX/Flamenco)
        │                              • data-mcp      (:9902)        • PyTorch / CUDA experiments
        ▼                              • browser-mcp   (:9903)        *(hosts Qwen4 / Agnes until
Mac Studio LLM Hub (128 GB, planned)   • worktree-mcp  (:9904)          Mac Studio arrives)*
  • MLX (mlx_lm.server / Splash)
  • Qwen4 Q4 / Muse Glimmer Q8 / LegoReview Q6 / Agnes 3.1 Flash
```

- **Current node:** Ubuntu 24.04 (WSL2), NVIDIA RTX 4080 (16 GB VRAM), AMD Ryzen 7 7700X, 32 GB DDR5 RAM.
- **Planned node:** Mac Studio (128 GB unified memory) — see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md) and [configs/models/manifest.md](configs/models/manifest.md).

---

## Managed Services & Port Map

Every service is supervised by `./scripts/shire.sh` (PID tracking, port-PID fallback, health checks, and logs under `~/.local/state/homelab/logs/`):

| Service | Port | Implementation | Role |
|---|---:|---|---|
| `qwen4` | `:9932` | `llama.cpp` CUDA (`scripts/inference/start_qwen4_webui.sh`) | Primary local LLM (`Qwen4-35B-A3B`, 128k ctx, `q4_0` KV) |
| `comfyui` | `:8188` | ComfyUI CUDA (`scripts/media/start_comfyui.sh`) | Flux.1-schnell FP8 image generation (mutually exclusive with `qwen4` on 16 GB VRAM) |
| `router` | `:9900` | `gateway/router.py` | Engine-agnostic OpenAI `/v1` role router, circuit breaker & telemetry |
| `workers-mcp` | `:9901` | `gateway/local_workers_mcp.py` + `gateway/local_executor.py` | Level A (`delegate_local`, `parallel_local`) & Level B (`execute_local_in_worktree`) local subagents |
| `data-mcp` | `:9902` | `gateway/data_analyst_mcp.py` | Sandboxed `pandas`/`numpy`/`matplotlib` CSV/Excel analysis + inline PNG charts |
| `browser-mcp` | `:9903` | `gateway/playwright_mcp.py` | Headless Chromium JS rendering & screenshots for text-only local models |
| `worktree-mcp` | `:9904` | `gateway/repo_worktree_mcp.py` | Isolated `git worktree` creation, bounded test checks, and clean diffs |
| `open-terminal` | `:8001` | `open-terminal` venv (`scripts/open-webui/start_open_terminal.sh`) | Antigravity ACP bridge (`OPEN_TERMINAL_AGENTS=antigravity`) |
| `whisper` | `:8002` | `gateway/whisper_server.py` (`faster-whisper`) | OpenAI-compatible `/v1/audio/transcriptions` STT (`large-v3-turbo`, CPU `int8` = 0 VRAM) |
| `open-webui` | `:8080` | `open-webui` venv (`scripts/open-webui/start_open_webui.sh`) | Unified chat, connectors, assistants, artifacts, and image/voice UI |

---

## What's Built

### 1. Local Inference Engines
- **Qwen4-35B-A3B (primary RTX 4080 workhorse):** Runs on `llama.cpp` CUDA (`--flash-attn on --jinja --cache-type-k q4_0 --cache-type-v q4_0`) with a full 128k (`131072`) context window inside ~12.1 GiB VRAM (`scripts/inference/start_qwen4_webui.sh`).
- **Agnes 3.1 Flash (hybrid CPU-MoE coding candidate):** Automated GGUF download (`scripts/inference/download_agnes.sh`) and hybrid GPU/CPU MoE launcher (`scripts/inference/start_agnes_webui.sh`, `--n-cpu-moe 26 --load-mode none`, `per_layer_token_embd.weight=CPU`) for 16 GB VRAM hosts.
- **Reproducible `llama.cpp` build & Pi CLI integration:** CUDA build script (`scripts/inference/build_llama_cpp.sh`), auto-starting Pi CLI launcher (`scripts/inference/qwen4.sh`), and Pi TypeScript extensions (`extensions/qwen4-autostart.ts`, `extensions/tokens-per-second-extension.ts`).

### 2. Heterogeneous Role Router & Telemetry (`:9900/v1`)
- **Zero-dependency stdlib proxy (`gateway/router.py`):** Configured declaratively in `configs/router/routes.toml` (`tomllib`). Exposes logical task roles (`homelab/auto`, `homelab/general`, `homelab/creative`, `homelab/review`, `homelab/fast`) over `/v1/models` and `/v1/chat/completions` (including SSE streaming and tool calls).
- **Two-tier `homelab/auto` routing:** Deterministic sub-millisecond Tier-1 regex/tool-presence rules (with optional Tier-2 classifier mode) plus a 1-hour first-message thread-stickiness cache.
- **Resilience & observability:** Per-backend 30s circuit breaker with ordered fallback across heterogeneous nodes, JSONL telemetry (`~/.local/state/homelab/router-telemetry.jsonl`), and inspection scripts (`scripts/watch_telemetry.py`, `scripts/probe_auto_routing.py`, `scripts/capture_router_peer.py`, `scripts/show_auto_peers.py`).

### 3. Local Streamable HTTP MCP Suite (`:9901–:9904`)
- **Local Workers MCP (`:9901`, `homelab-workers`):** Lets frontier agents offload work to free local models through `homelab-router`:
  - `list_local_roles` — reports live roles and backend health.
  - **Level A (`delegate_local`, `parallel_local`):** Single-shot delegation and concurrent multi-role fan-out for reviews, drafting, summarization, and log triage.
  - **Level B (`execute_local_in_worktree`):** Autonomous local read/edit/test agent loop (`gateway/local_executor.py`) inside a disposable git worktree; runs a deterministic verification command and returns only the final `git diff`, verify result, and token/TPS stats.
- **Data Analyst MCP (`:9902`, `homelab-data-analyst`):** `inspect_dataset` and `run_analysis` run bounded 20s Python subprocesses (`pandas`, `numpy`, `matplotlib`) so LLMs never eyeball CSV/Excel math, auto-saving inline PNG charts.
- **Playwright Browser MCP (`:9903`, `homelab-browser`):** `browse_read` and `browse_screenshot` render JS-heavy pages in headless Chromium and return compact text + labeled links.
- **Git Worktree MCP (`:9904`, `homelab-worktree`):** `create_worktree`, `list_worktrees`, `show_diff`, `run_check` (60s timeout), and `remove_worktree`, confined strictly to `~/projects`.

### 4. Local-First Frontier Orchestration (Antigravity IaC)
- Declarative Antigravity configuration under `configs/antigravity/`:
  - `GEMINI.md` — always-on local-first routing rules (defaults scoped coding tasks to Level B `execute_local_in_worktree`, reviews/drafts/fan-out to Level A, keeps tiny 1–3 line edits and irreversible actions in frontier, and falls back gracefully if local GPU is in `media` mode).
  - `mcp_config.json` — wires `homelab-workers` (`http://127.0.0.1:9901/mcp`).
  - `skills/local-orchestration/SKILL.md` — delegation playbook for frontier orchestrators.
  - `hooks.json` + `hooks/local_first_guard.py` — zero-dependency PreToolUse hook matching `edit_file|write_file` that denies direct edits inside git repos under `~/projects` while `homelab-workers` (`:9901`) and `homelab-router` (`:9900`) are healthy with a closed-circuit backend; fails open automatically for non-edit tools, paths outside `~/projects`, non-git directories, unreachable backends, or open circuit breakers; supports a human override via `~/.local/state/homelab/allow-frontier-edit` or `LOCAL_FIRST_GUARD_BYPASS=1` (intentionally omitted from the denial message to prevent self-bypass); covered by stdlib unit tests in `tests/test_local_first_guard.py`.
- Synced idempotently into `~/.gemini/config/` without clobbering unrelated user servers via `scripts/sync_antigravity.py` (also installs hook scripts and merges `hooks.json` without clobbering unrelated hooks; also run by `./scripts/shire.sh sync`).

### 5. Declarative Open WebUI IaC (`:8080`)
- Runs in isolated `uv` virtualenvs outside Git (`~/.local/share/homelab-open-webui/` and `~/.local/share/homelab-open-terminal/`) with CPU embeddings (0 VRAM), DuckDuckGo web search, persistent Memory, and per-user OAuth 2.1 Notion MCP (see [docs/connectors.md](docs/connectors.md)).
- **3 Role-Mapped Assistants (`configs/open-webui/assistants.json`):**
  - *Personal Assistant* (`homelab/fast`) — daily planning, web search, interactive HTML/Mermaid artifacts.
  - *Coaching Assistant* (`homelab/general` + Notion + Data Analyst) — client check-in summaries with read-first and ask-before-writing Notion guardrails.
  - *Marketing Assistant* (`homelab/creative` + Notion + Data Analyst + Browser) — Instagram Reels/carousels, hooks, engagement CSV charts, and content calendars.
- **7 Slash-Command Prompts (`configs/open-webui/prompts.json`):** `/checkin-summary`, `/reel-hooks`, `/content-calendar`, `/analyze-csv`, `/code-review`, `/paper-brief`, and `/handoff` (compact 0%-context thread continuation brief).
- **UI Filter Plugin (`configs/open-webui/functions/usage_display.py`):** 0-token context window & generation tok/s bar.
- **One-login sync (`./scripts/shire.sh sync`):** Syncs Open WebUI config/connectors, assistants, prompts, UI filters, and Antigravity IaC in one pass (plus `sync_open_webui_images.py` for ComfyUI).

### 6. Media, Diffusion & Voice Stack
- **ComfyUI + Flux.1-schnell FP8 (`:8188`):** CUDA install, model download (`~17.2 GB` to `~/models/comfyui/checkpoints/`), and 4-step API workflow (`configs/comfyui/flux1_schnell_api.json`, `configs/open-webui/images.json`) wired natively into Open WebUI.
- **Whisper STT (`:8002/v1`):** `gateway/whisper_server.py` wrapping `faster-whisper` (`large-v3-turbo`) behind OpenAI's `/v1/audio/transcriptions` endpoint (`WHISPER_DEVICE=cpu` + `int8` by default for 0 VRAM, or `WHISPER_DEVICE=cuda`).

### 7. Operations, Verification, Backup & macOS Readiness
- **Automated Stack Verification (`./scripts/shire.sh verify`):** 13-check end-to-end suite (`scripts/verify_stack.sh`) testing every service health endpoint, router `/v1/models`, MCP tool discovery on all 4 MCP servers, Open Terminal agents, Antigravity local-first IaC, and `eval_routing.py`.
- **Live Hot-Backup & Restore (`./scripts/shire.sh backup`, `scripts/restore_state.sh`):** Uses Python's `sqlite3` online backup API to snapshot live `webui.db` without corruption, bundles uploads + `~/.config/homelab`, rotates archives, and supports optional encrypted `rclone` upload.
- **Cross-OS Bootstrap & macOS `launchd` (`./scripts/shire.sh bootstrap`, `./scripts/shire.sh install-services`):** Idempotent Linux/macOS venv bootstrap plus `scripts/install_launchd.sh` to generate and load `~/Library/LaunchAgents/com.homelab.*.plist` (`RunAtLoad` + `KeepAlive`) on the Mac Studio hub.
- **Diagnostics & CUDA:** HTTP request capture proxy (`tools/capture_proxy.py`, `tools/capture_pi_request.sh`, `tools/analyze_pi_request.py`) and CUDA sanity kernel (`cuda/vector_add.cu`).

---

## Benchmarks & Measured Baselines

| Suite | Command | Measured Result |
|---|---|---|
| **Throughput & Context Scaling** | `./benchmarks/run_llama_bench.sh`, `./benchmarks/measure_context.sh` | `Qwen4-35B-A3B` (`UD-IQ2_XXS`, 128k ctx, `q4_0` KV): **~2,956 tok/s** prefill, **~91 tok/s** gen (~12.1 GiB VRAM) |
| **Tool-Calling Reliability** | `./benchmarks/eval_tool_calling.py` | `qwen4-local`: **5/5** (`0.78–2.77s`/case); `agnes-3.1-flash-local`: **5/5** (`1.97–8.69s`/case) |
| **Prompt Routing (`homelab/auto`)** | `./benchmarks/eval_routing.py` | Tier-1 deterministic rules: **12/12** passed |
| **Level A vs Level B Orchestration** | `./benchmarks/eval_orchestration.py` | Both levels **2/2** passed on `qwen4-local`; Level B cut estimated frontier tokens by **~79–81%** (`5,580 → 1,200` and `5,227 → 993`) in isolated worktrees |
| **Frontier Acceptance Audit** | `./scripts/benchmark_orchestration.sh mark` / `audit` | Live telemetry audit against [docs/orchestration-acceptance-test.md](docs/orchestration-acceptance-test.md) & `benchmarks/fixtures/` |

Additional experiment runners and statistical analysis scripts live in `benchmarks/` (including TG outlier diagnosis via `diagnose_tg_outlier.sh` / `analyze_tg_outlier.py` and Phase 1–2 methodology notes in [docs/corrected-baseline-metrics.md](docs/corrected-baseline-metrics.md)).

---

## Quick Start

### Fresh machine (one command)

Works on Ubuntu 22.04 / 24.04 / 26.04 (native Linux or WSL2) and both NVIDIA and AMD GPUs — the distro repos and GPU backend are auto-detected. Python 3.12 is provisioned via `uv` rather than `apt`, so it works regardless of the distro's system Python (e.g. Ubuntu 26.04's Python 3.14) and requires no environment-preserving sudo flag (`sudo-rs`-safe).

```bash
sudo ./scripts/setup_host.sh      # one-time: apt build deps, GPU toolkit (CUDA or ROCm), uv + Python 3.12
./scripts/setup.sh                # builds llama.cpp, downloads Qwen4, installs venvs, then launches the stack
```

**What the model download does:** `setup.sh` fetches Qwen4-35B-A3B (UD-IQ2_XXS quant, the same pinned Hugging Face revision as the reference node) — two GGUF shards, ~23 GB total — into `~/models/unsloth/Qwen4-35B-A3B-GGUF/`, verifying each shard against a pinned sha256 and resuming interrupted downloads. Re-runs skip it if the checksums already pass.

**Verify everything is up:**

```bash
./scripts/shire.sh status   # per-service port / health / PID table
```

Every service should show `ok`. Then open http://127.0.0.1:8080 (Open WebUI) and create an account — the first account becomes Admin. A quick end-to-end check that the model actually answers:

```bash
curl -s http://127.0.0.1:9932/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"qwen4-local","messages":[{"role":"user","content":"Say hello in one word."}]}'
```

Notes for re-runs and variants:
- `scripts/setup.sh` is fully idempotent; `--no-up` installs without launching.
- `SKIP_COMFYUI=1` skips the ~5 GB ComfyUI/PyTorch install (required on AMD — the ComfyUI installer pins CUDA PyTorch; on NVIDIA it's optional).
- On AMD (e.g. RX 7900 XT): `setup_host.sh` installs the ROCm userland instead of CUDA, and `setup.sh` builds llama.cpp with `GGML_HIP` for the detected `gfx` target. Decode speed should be comparable to the 4080 reference (Qwen4-35B-A3B is memory-bandwidth-bound), though prefill is typically slower on ROCm.
- Native Linux needs nothing beyond `setup_host.sh` (the in-kernel `amdgpu` driver provides `/dev/kfd`). On WSL2, install the Windows-side AMD Adrenalin driver first so `/dev/kfd` exists inside the distro.

### Day-to-day operation

```bash
# First-time OS-aware setup (installs Open WebUI, Open Terminal, Whisper, tools, & ComfyUI on Linux)
./scripts/shire.sh bootstrap

# Start/stop stack profiles
./scripts/shire.sh up llm        # qwen4 + router + 4 MCP servers + open-terminal + whisper + open-webui
./scripts/shire.sh up media      # stops qwen4, starts comfyui + router + 4 MCP servers + open-terminal + whisper + open-webui
./scripts/shire.sh restart <svc> # restart a single service
./scripts/shire.sh down [svc]    # stop one service or all managed services

# Inspect, sync, verify, and back up
./scripts/shire.sh status        # live port, health, PID, and log table
./scripts/shire.sh logs <svc>    # tail last 40 lines of a service log
./scripts/shire.sh sync          # sync Open WebUI config/assistants/prompts/filters + Antigravity IaC
./scripts/shire.sh verify        # run 13-check end-to-end verification suite
./scripts/shire.sh backup        # online SQLite hot-backup of webui.db + uploads + secrets
```

- **Pi CLI on local Qwen4 (auto-starts server when needed):** `./scripts/inference/qwen4.sh`
- **Swap local LLM to Agnes 3.1 Flash (hybrid CPU-MoE):** `./scripts/shire.sh down qwen4 && ./scripts/inference/start_agnes_webui.sh`
- **macOS auto-start LaunchAgents:** `./scripts/shire.sh install-services` (or `--dry-run`)

---

## Repository Layout

```text
shire/
├── configs/
│   ├── antigravity/        # Always-on local-first GEMINI.md, mcp_config.json, local-orchestration skill, hooks/ & hooks.json
│   ├── comfyui/            # Flux.1-schnell 4-step API workflow for Open WebUI
│   ├── models/             # Canonical two-node model & workload manifest
│   ├── open-webui/         # Backends, assistants, slash prompts, ComfyUI image config, UI filter plugins
│   └── router/             # Role-to-backend routing table & homelab/auto config (routes.toml)
├── gateway/                # Role router, Local Workers/Executor, Data Analyst, Playwright, Worktree MCPs, Whisper STT
├── scripts/
│   ├── shire.sh            # Unified stack supervisor (bootstrap, up, down, status, sync, verify, backup, install-services)
│   ├── gateway/            # Launchers for router and all 4 MCP servers
│   ├── inference/          # llama.cpp build, Qwen4 & Agnes download/launch, Pi CLI wrapper, TPS monitor
│   ├── media/              # ComfyUI (Flux.1-schnell), Whisper STT, and MCP tools installers/launchers
│   ├── open-webui/         # Open WebUI & Open Terminal installers/launchers + declarative sync scripts
│   └── *.sh / *.py         # verify_stack, backup/restore, install_launchd, sync_antigravity, telemetry & routing probes
├── benchmarks/             # Throughput, context/VRAM, TG outlier, routing, tool-calling, & Level A/B orchestration evals
├── extensions/             # Pi harness extensions (qwen4-autostart, tokens-per-second)
├── tools/                  # Local HTTP request capture proxy & analyzer
├── docs/                   # Runbooks, connector guides, acceptance tests, and benchmark reports (+ docs/assets/shire.png)
├── cuda/                   # GPU/CUDA sanity check (vector_add.cu)
└── tests/                  # Stdlib unit tests (local-first-guard PreToolUse hook)
```

---

## Documentation

- [configs/models/manifest.md](configs/models/manifest.md) — Current RTX 4080 setup and planned Mac Studio + RTX 4080 two-node workload split
- [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md) — Mac Studio migration, MLX/Splash, LaunchAgents, and Tailscale Serve runbook
- [docs/connectors.md](docs/connectors.md) — Open WebUI OAuth 2.1 cloud connectors + local MCP wiring
- [docs/orchestration-acceptance-test.md](docs/orchestration-acceptance-test.md) — End-to-end frontier-to-local orchestration acceptance checklist
- [docs/local-orchestrator.md](docs/local-orchestrator.md) — Local orchestration design notes
- [docs/corrected-baseline-metrics.md](docs/corrected-baseline-metrics.md) & [docs/inference-experiments.md](docs/inference-experiments.md) — Serving baselines, context scaling, and methodology
- [docs/tps-metrics.md](docs/tps-metrics.md) & [docs/environment.md](docs/environment.md) — TPS instrumentation and host environment details

---

## Security & Git Hygiene

- Model weights (`*.gguf`, `*.safetensors`, `*.bin`), virtualenvs, Open WebUI SQLite data (`~/.local/share/homelab-open-webui/`), and secrets (`~/.config/homelab/`) stay out of Git.
- Local inference servers, router, MCP servers, Whisper, and Open Terminal bind strictly to `127.0.0.1`; remote access for MacBook/Tether runs over private **Tailscale Serve** HTTPS (see [docs/mac-studio-bootstrap.md](docs/mac-studio-bootstrap.md)).
- `homelab-worktree` and `execute_local_in_worktree` are confined to git repositories under `~/projects` and operate inside disposable worktrees so the main working tree is never mutated unreviewed.
- `local-first-guard` enforces local-first delegation at the PreToolUse tool-call boundary, fails open when local backends are unavailable, and omits its bypass hint from denial messages.
