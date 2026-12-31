# Environment and runbook

Last verified: 2026-12-28. All numbers below were measured on this machine unless marked otherwise.

## Stack

```text
Pi 1.12.0 (agent harness: prompts, tools, tool execution)
  └─ HTTP, OpenAI-compatible, Bearer key ──> llama.cpp router on 127.0.0.1:9931
        └─ spawns one llama-server child per loaded model (--models-max 1)
              └─ GGUF weights ──> CUDA backend ──> RTX 4080 (sm_89)
```

The inference server only generates text and tool-call JSON. Pi parses tool calls, runs them, and appends results to the conversation.

## Versions and locations

| Component | Version / value | Location |
|---|---|---|
| OS | Ubuntu 24.04.1 LTS, WSL 2.2.4, kernel 5.15.153.1 | |
| GPU driver (Windows) | 560.94, supports CUDA ≤ 12.6 | exposed via `/usr/lib/wsl/lib` |
| CUDA Toolkit | 12.6.85 (`cuda-toolkit-12-6`, NVIDIA wsl-ubuntu repo) | `/usr/local/cuda-12.6` (5.0 GB) |
| Compiler | GCC 13.3, CMake 3.28 | |
| llama.cpp | v1.2.0, commit `7b923e60af99239b876f33c192b736623ab573cf` | `~/src/llama.cpp`, binaries in `build/bin` |
| Model | Qwen3.5-9B Q5_K_M, see `configs/models/manifest.md` | `~/models/bartowski/Qwen_Qwen3.5-9B-GGUF/` |
| API key | random hex, owner-only file | `~/.config/homelab/llama-api-key` |
| Pi | 1.12.0, `/login llama.cpp` → `http://127.0.0.1:9931` | `~/.pi/agent` |

Never install `cuda`, `cuda-12-6`, `cuda-drivers`, or `nvidia-driver-*` inside WSL — they would shadow the Windows driver.

## Rebuild from scratch

```bash
scripts/build_llama_cpp.sh          # ~7.5 min at -j 6
```

Flags: `GGML_CUDA=ON`, `CMAKE_CUDA_ARCHITECTURES=89`, `LLAMA_OPENSSL=OFF` (server cannot download models; we fetch and checksum them ourselves), tests/examples off.

CUDA sanity check:

```bash
nvcc -O2 -arch=sm_89 -o build/vector_add cuda/vector_add.cu && ./build/vector_add
```

## Daily use

| Task | Command |
|---|---|
| Start router (foreground, Ctrl+C stops) | `scripts/start_server.sh` |
| Stop router from elsewhere | `pkill -x llama` |
| Health | `curl 127.0.0.1:9931/health` |
| Use in Pi (thinking, default) | fresh session → `/model` → `qwen3.5-9b-q5` |
| Use in Pi (quick, no thinking) | `/model` → `qwen3.5-9b-q5-fast` (same weights; switching reloads, ~2 s) |
| Agent eval | `evaluations/run_agent_eval.sh <off\|medium> [runs]` |
| Capture what Pi sends | `PORT=9930 scripts/start_server.sh`, then `tools/capture_pi_request.sh` |
| Switch back to cloud | `/model` → `gpt-6.2-sol` |
| Copy API key to clipboard | `tr -d '\n' < ~/.config/homelab/llama-api-key \| clip.exe` |
| Engine benchmark (router stopped) | `benchmarks/run_llama_bench.sh` |
| Summarize benchmark | `benchmarks/summarize_llama_bench.py benchmarks/results/raw/*.jsonl` |

Model settings live in `configs/llama/presets.ini`. Use a fresh Pi session for the local model so a long cloud conversation is not replayed into the local window.

### Qwen4 on demand in Pi

In normal Pi, select **Qwen4 Local** from `/model`. The custom provider in `~/.pi/agent/models.json` uses the separate loopback server at `http://127.0.0.1:9932/v1`; no `/login` is needed. The global Pi extension symlink points to `extensions/qwen4-autostart.ts` in this repo. Selecting the model starts the transient user service `homelab-qwen4.service`; opening a saved Qwen4 session starts it on the first request instead. It reuses a healthy server if one already exists.

Run `/qwen4-stop` in Pi before GPU training. It stops only the service managed by the extension, not a server started in a terminal. The service is shared across Pi sessions and stays running when you switch models or exit Pi. Nothing starts at Windows boot. If startup fails, run `journalctl --user -u homelab-qwen4.service -n 30` in WSL.

## Model defaults

| Preset | Thinking (Pi `modelThinkingLevels`) | Sampling (server-side; Pi sends none) | Context |
|---|---|---|---|
| `qwen3.5-9b-q5` | medium (on) | temp 0.6, top_p 0.95, top_k 20, min_p 0, presence 0 — Qwen "thinking, precise coding" | 131,072 |
| `qwen3.5-9b-q5-fast` | off | temp 0.7, top_p 0.8, top_k 20, min_p 0, presence 0 — Qwen "non-thinking" but presence held at 0 | 131,072 |

Verified via `/props?model=<id>`. Before 2026-12-28 16:40 all evals used llama.cpp defaults (temp 0.8, top_k 40, top_p 0.95, min_p 0.05). Presence penalty 1.5 (Qwen's general recommendation) is untested; candidate experiment once harder fixtures exist. No `--reasoning-budget` yet: measure typical reasoning length first.

## Context size (Experiment B, `benchmarks/measure_context.sh`, `benchmarks/results/raw/context_20261228_174243`)

Model trained to 262,144 tokens. Windows apps used 1,307 MiB VRAM during this run (53 MiB earlier the same day).

| ctx | KV MiB | compute MiB | model total MiB | free with 1.3 GiB Windows use |
|---|---|---|---|---|
| 32k | 1,024 | 136 | 7,343 | 7.7 GiB |
| 64k | 2,048 | 168 | 8,399 | 6.5 GiB |
| 128k (default) | 4,096 | 232 | 10,511 | 4.4 GiB |
| 192k | 6,144 | 296 | 12,623 | 2.4 GiB |

+1,056 MiB per 32k of context. Generation vs tokens already in context: 95.8 / 85.9 / 75.0 / 59.2 t/s at 0 / 32k / 64k / 128k (-10 / -22 / -38%); bandwidth model (weights + full KV read per token) predicted -15 / -26 / -41%. Empty-context speed was 95.8 vs 107 earlier: the GPU was shared with an active Windows app.

## GPU memory budget (Qwen3.5-9B Q5_K_M, ctx 16384, 1 slot, flash attention)

At ctx 32768 (current default): 7,398 MiB used (nvidia-smi), +530 MiB vs 16k = +512 MiB KV + slightly larger compute buffer.

| Component | MiB | Source |
|---|---|---|
| Weights on GPU | 5,858 | llama.cpp load log |
| Token embeddings (host RAM, not VRAM) | 667 | llama.cpp load log |
| KV cache (8 full-attention layers × 4 KV heads × 256 dim × K+V × fp16 = 32 KiB/token) | 512 | log; matches calculation exactly |
| Recurrent state (24 linear-attention layers, context-independent) | 50 | log |
| Compute buffers | 120 | log |
| **Total VRAM used (nvidia-smi)** | **6,868** | 9,183 MiB free |

Windows desktop + CUDA context take ~1.3 GiB, so plan around ~15 GiB usable, not 16.

## Baseline performance

llama-bench, 5 repetitions, medians (`benchmarks/results/raw/*_20261228_162031.jsonl`):

| Test | t/s | Note |
|---|---|---|
| pp512 / pp2048 / pp8192 | 8,316 / 8,246 / 8,025 | compute-bound; hybrid attention keeps it nearly flat |
| tg128, empty context | 107.3 | ≈ 660 GB/s effective, ~92% of 717 GB/s published bandwidth |
| tg128 @ 4k / 12k context | 105.7 / 101.3 | slowdown matches extra KV bytes read (predicted 2.2% / 6.6%, measured 1.7% / 5.8%) |

Through the server: ~101 t/s generation. Pi agent task (`evaluations/fixtures/ewma_bug`): solved in 8 model calls, ~16 s model time, Pi overhead ≈ 1,900 prompt tokens, final context 4,214 tokens. Thinking was off.

Vector add (one cold launch): 481 GB/s — plausibility check only.

## Agent evals (`evaluations/fixtures/ewma_bug`, 3 runs each, ground-truth grading)

| Condition | Pass | Median wall | Output tokens | Real tool errors |
|---|---|---|---|---|
| thinking off, llama.cpp default sampling | 3/3 | 7.8 s | 541–767 | 0–1 |
| thinking on, llama.cpp default sampling | 3/3 | 13.8 s | 921–1,189 | 0–2 |
| thinking on, Qwen coding sampling (current default) | 3/3 | 13.2 s | 990–2,026 | 0–1 |

Task too easy to discriminate settings; within-condition variance (10–24 s) exceeds between-condition differences. Recurring model slip: drops the leading `/` from absolute paths in `read`, then self-recovers. Results: `evaluations/results/ewma_bug_*`.

### Suite campaign (2026-12-28, 10 runs x 5 tasks x 2 conditions, hidden-test grading)

`evaluations/run_campaign.sh`; results `evaluations/results/suite_medium_20261228_165144`, `suite_off_20261228_171641`.

| Task | think on: pass / wall / out tok | think off: pass / wall / out tok |
|---|---|---|
| ewma_bug | 10/10 / 16.6 s / 1,292 | 10/10 / 7.8 s / 605 |
| cs336_bpe | 10/10 / 27.7 s / 2,413 | 10/10 / 15.7 s / 1,472 |
| cs336_attention (4 bugs) | 10/10 / 39.8 s / 3,441 | 10/10 / 30.9 s / 2,523 |
| quant_leakage | 10/10 / 35.1 s / 3,141 | 10/10 / 24.3 s / 1,545 |
| portfolio_interface (multi-file) | 9/10 / 28.4 s / 2,394 | 10/10 / 35.5 s / 2,878 |
| **Overall** | **49/50** | **50/50** |

- Suite is at ceiling for this model (99/100): cannot discriminate settings by pass rate. Needs a harder tier.
- The single failure passed visible tests but not hidden ones: docstring claimed "sorted by date", code never sorted (visible data happened to be sorted).
- Thinking off on the multi-file task: 20 real tool errors (14 failed exact-match `edit`s, 6 missing-leading-`/` paths) vs 0 with thinking on; retries absorbed them but made it slower (35.5 vs 28.4 s).

## Harness context cost (Experiment F, `evaluations/results/pi_request_20261228_163651`)

Captured with `tools/capture_pi_request.sh`; counted with the model's own template and tokenizer.

| Component | Tokens |
|---|---|
| Tool definitions, 4 tools (rendered; ~715 raw JSON + ~200 template instructions) | 916 |
| Pi system prompt (of which `<docs>` pointers: 321) | 591 |
| This repo's `AGENTS.md` | +385 |
| Template overhead | 15 |
| **Total before any conversation** | **1,526 bare / 1,911 in repo** |

Pi sends `max_tokens` = remaining context, `chat_template_kwargs: {enable_thinking, preserve_thinking: true}`, and no sampling parameters. Tools are rendered as text into the system prompt; the model emits XML-style `<tool_call>` blocks that llama.cpp parses back into JSON `tool_calls`.

## Known issues

- **Pi caches each local model's context window** in `~/.pi/agent/models-store.json`. Headless commands (`pi --list-models`, `pi update --models`) read the cache; opening the interactive `/model` selector refreshes it from the router (loaded model `n_ctx` > preset `--ctx-size` > cache). After changing `ctx-size`, restart the router, then open `/model` once.

- **Stale Python bytecode in eval grading:** Python validates `__pycache__` by source mtime (whole seconds) + size. A same-size edit within the same second (e.g. swapping two terms) silently runs the old bytecode. All eval scripts export `PYTHONDONTWRITEBYTECODE=1`. Found by `evaluations/verify_fixtures.sh`.

- **llama-bench tg outlier (parked):** occasionally one tg repetition runs ~4× slower (26.3–26.8 t/s), always repetition 4. Diagnosed with `benchmarks/diagnose_tg_outlier.sh` (`results/raw/outlier_20261228_162834`): GPU telemetry stays normal during the slow rep (2820 MHz, ~261 W, 98% util, no throttle reasons), so it is not throttling or OS preemption. llama-bench feeds unseeded `std::rand()` token IDs, so each repetition index sees identical tokens across runs — explaining the fixed position. Intermittent even with identical inputs (graphs on: 2 of 5 tg tests; graphs off: first try). Not observed in server timings. Mitigation: report medians, keep raw samples. Next step if needed: Nsight Systems trace of one repetition.
- **CUDA graphs:** +7% generation (107.5 vs 100.4 t/s with `GGML_CUDA_DISABLE_GRAPHS=1`) at identical clocks — removes per-kernel CPU launch overhead. Keep enabled (default).
- **Thinking can run away:** for raw API requests (no `enable_thinking` sent), thinking is on; a short question consumed 1,500 reasoning tokens and hit `finish_reason: length`. Budget `max_tokens` accordingly or disable via `chat_template_kwargs.enable_thinking=false`.
- The GGUF's multi-token-prediction head (layer 32, ~250 MB) is ignored by llama.cpp; relevant for later speculative-decoding work.
