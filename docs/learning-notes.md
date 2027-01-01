# Learning Notes: Local LLM Inference Engineering

## Experiment 1: Baseline Qwen3.5-9B-Q5_K_M on RTX 4080

### Hardware Configuration
- **GPU**: NVIDIA GeForce RTX 4080 (Ada Lovelace, compute capability 8.9)
- **VRAM**: 16 GB GDDR6X
- **VRAM Usage**: ~12 GB (model weights + KV cache)
- **Headroom**: ~4 GB

### Performance Metrics

| Metric | Value | Notes |
|--------|-------|-------|
| **Prompt Throughput** | ~80 tok/s (1.4 ms/tok) | Excellent for 9B model |
| **Generation Throughput** | ~10 tok/s (11.5 ms/tok) | Solid for RTX 4080 |
| **Context Window** | 131k max (16k typical) | KV cache scales with context |
| **Model Size** | 7.1 GB (Q5_K_M) | Fits comfortably in VRAM |

### Key Observations

1. **Prompt Processing** is fast (~50ms for 30 tokens) due to parallel attention computation
2. **Generation** is the bottleneck (~11.5ms per token) - sequential autoregressive decoding
3. **KV Cache** is the main memory consumer beyond model weights
4. **Flash Attention** is enabled (via `--flash-attn on`) - helps with long sequences

### Technical Details

#### Memory Breakdown (Estimated)
- Model weights: ~6.5 GB (Q5_K_M quantized)
- KV cache: ~4-5 GB (depends on context length)
- Activations/buffers: ~1 GB
- Total: ~12 GB

#### Throughput Analysis
- Prompt throughput > Generation throughput (expected)
- Generation limited by memory bandwidth (~1TB/s on RTX 4080)
- 10 tok/s = ~100 tokens per 10 seconds
- For a 2048 token response: ~3 minutes generation time

### Next Experiments

1. **Quantization Comparison**: Q4_K_M vs Q5_K_M vs Q6_K
2. **Context Length**: 8k vs 16k vs 32k
3. **CPU vs GPU**: Partial offloading vs full offloading
4. **MoE Architecture**: Understanding expert routing overhead

### Key Concepts to Study

1. **GGUF Format**: Grouped Quantized Unifying Format
   - Weight-only quantization
   - Mixed precision per tensor
   - Scale factors for dequantization

2. **KV Cache**
   - Key-value pairs for attention
   - Grows linearly with context length
   - Can be quantized (IQ2_XX, IQ3_XX)

3. **Flash Attention**
   - I/O aware attention
   - Reduces HBM access
   - Critical for long contexts

4. **Speculative Decoding**
   - Draft model proposes tokens
   - Main model validates
   - Can 2-3x generation speed

### References

- [llama.cpp GitHub](https://github.com/ggml-org/llama.cpp)
- [GGUF Format](https://github.com/ggml-org/llama.cpp/blob/master/docs/gguf.md)
- [Flash Attention](https://arxiv.org/abs/2205.14135)
- [Qwen3.5 Model Card](https://huggingface.co/Qwen/Qwen3.5-9B)

---

*Generated: 2026-12-28*
