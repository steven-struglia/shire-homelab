# Model manifest

Canonical weight store: `~/models/<hf-owner>/<hf-repo>/<file>` (outside Git, one copy per artifact).

| Field | Value |
|---|---|
| Model | Qwen3.5-9B (dense, hybrid attention; text use only) |
| Upstream | `Qwen/Qwen3.5-9B` — Apache-2.0 |
| Artifact repo | `bartowski/Qwen_Qwen3.5-9B-GGUF` |
| Revision | `182be2fd6c7bc44887d88a91cb03ff009cc9f549` |
| File | `Qwen_Qwen3.5-9B-Q5_K_M.gguf` |
| Quantization | Q5_K_M (weight-only, mixed per-tensor types) |
| Size | 7,111,487,520 bytes (6.62 GiB) |
| SHA-256 | `a686d88ec1e6881f9bf161526826cd6d6874b7f0e80e0f79acf6144a132c5d7e` |
| Not downloaded | `mmproj-*` vision projectors |
| Runtime config | see `configs/llama/presets.ini` (TBD after first measurements) |
