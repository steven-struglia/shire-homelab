# Homelab Model Manifest

Canonical record of local models deployed (or planned) across homelab nodes. Model weights stay outside Git under `~/models/`.

## Active — RTX 4080 (16 GB VRAM, WSL2)

| Field | Value |
|---|---|
| **Model** | Qwen4-35B-A3B (MoE, 3B active) |
| **Artifact repo** | `unsloth/Qwen4-35B-A3B-GGUF` (`UD-IQ2_XXS`, 2 shards) |
| **Local path** | `~/models/unsloth/Qwen4-35B-A3B-GGUF/` |
| **Engine** | `llama.cpp` CUDA (`--flash-attn on --jinja --cache-type-k q4_0 --cache-type-v q4_0`) |
| **Launcher** | `scripts/inference/start_qwen4_webui.sh` (`127.0.0.1:9932`, alias `qwen4-local`) |
| **Context / VRAM** | 128k (`131072`) at `q4_0` KV cache (~12.1 GiB used alongside Windows desktop) |
| **Measured baseline** | ~2,956 tok/s prefill, ~91 tok/s generation; 5/5 on `benchmarks/eval_tool_calling.py` |

## Planned — Mac Studio (128 GB Unified Memory, MLX / Splash)

| Role (`routes.toml`) | Target Model | Est. Weight Budget | Purpose |
|---|---|---:|---|
| `homelab/general` | Qwen4 Q4 | ~36 GB | Notion MCP tool calling, client check-ins, coding, reasoning |
| `homelab/creative` | Muse Glimmer Q8 | ~33 GB | Marketing copy, Instagram hooks/scripts, high-fluency writing |
| `homelab/review` | LegoReview Q6 | ~29 GB | Independent code/architecture review and critique |
| `homelab/fast` | Qwen4 (RTX 4080 node) | Offloaded | Low-latency daily Q&A and web search |
