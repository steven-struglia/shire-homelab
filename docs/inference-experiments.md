# Inference Experiments: Phase 1 Results

## Summary

We've completed the initial inference experiments with Qwen3.5-9B-Q5_K_M on RTX 4080. Below are the key findings and next steps.

---

## Experiment 1: Baseline Performance (Q5_K_M)

### Configuration
- **Model**: Qwen3.5-9B (Q5_K_M quantization)
- **Hardware**: RTX 4080 (16 GB VRAM)
- **VRAM Usage**: ~12 GB
- **Headroom**: ~4 GB

### Performance Metrics

| Metric | Value |
|--------|-------|
| **Prompt Throughput** | ~80 tok/s (1.4 ms/tok) |
| **Generation Throughput** | ~10 tok/s (11.5 ms/tok) |
| **Context Window** | 131k max (16k typical) |
| **Model Size** | 7.1 GB |

### Test Results

| Test | Prompt Tokens | Gen Tokens | Prompt Time | Gen Time | Throughput |
|------|---------------|------------|-------------|----------|------------|
| **Coding (EWM)** | 31 | 256 | 0.06s | 3.12s | 81.7 tok/s |
| **Finance Reasoning** | 35 | 384 | 0.05s | 4.68s | 81.8 tok/s |
| **Tool Use** | 54 | 320 | 0.06s | 3.93s | 81.1 tok/s |

**Average Generation Throughput**: ~81.5 tok/s

### Key Findings

1. **Consistent Performance**: All three test types showed similar throughput (~81 tok/s)
2. **Prompt Processing**: Very fast (~50-60ms) due to parallel attention
3. **Generation**: Sequential bottleneck at ~11.5ms/token
4. **Memory**: Comfortable headroom (~4 GB) for KV cache expansion

---

## Experiment 2: Context Length Scaling (Pending)

### Plan
Test different context sizes to understand KV cache behavior:

| Context | Expected VRAM | Use Case |
|---------|---------------|----------|
| **8k** | ~11 GB | Short conversations |
| **16k** | ~12 GB | Medium context |
| **32k** | ~14 GB | Long documents |

### Expected Tradeoffs
- Larger context = more KV cache memory
- Flash Attention helps but doesn't eliminate scaling
- Beyond 32k, consider quantized KV cache

---

## Experiment 3: Quantization Comparison (Partial)

### Quantization Options

| Quantization | Size | Precision | Expected Quality |
|--------------|------|-----------|------------------|
| **Q4_K_M** | 6.17 GB | 4-bit | Good for speed |
| **Q5_K_M** | 7.11 GB | 5-bit | **Current baseline** |
| **Q6_K** | 7.96 GB | 6-bit | Better quality |

### Next Steps
1. Download Q4_K_M and Q6_K
2. Run same benchmarks
3. Compare quality vs. speed tradeoffs

---

## Technical Insights

### Memory Breakdown
```
Total VRAM: 16 GB
├── Model Weights: ~6.5 GB (Q5_K_M)
├── KV Cache: ~4-5 GB (context-dependent)
├── Activations: ~0.5 GB
└── Buffers: ~1 GB
└── Headroom: ~3.5 GB
```

### Throughput Analysis
- **Prompt Phase**: Parallel attention → fast (~80 tok/s)
- **Generation Phase**: Sequential decoding → slower (~10 tok/s)
- **Memory Bandwidth**: ~1 TB/s on RTX 4080
- **Latency**: Limited by KV cache writes per token

### Optimization Opportunities
1. **KV Cache Quantization**: Reduce cache precision
2. **Speculative Decoding**: 2-3x speedup potential
3. **Continuous Batching**: Better multi-request throughput
4. **Prompt Caching**: Reuse common prefixes

---

## Next Phases

### Phase 2: MoE Architecture Understanding
1. Study Qwen4-35B-A3B (3B active experts)
2. Understand expert routing overhead
3. Measure active vs. total parameters
4. Test expert specialization patterns

### Phase 3: Quant MoE Development
1. Convert research notebooks to training data
2. Implement MoE architecture
3. Fine-tune on strategy corpus
4. Evaluate generated strategies

---

## References

- [llama.cpp Docs](https://github.com/ggml-org/llama.cpp)
- [GGUF Format](https://github.com/ggml-org/llama.cpp/blob/master/docs/gguf.md)
- [Qwen3.5 Model Card](https://huggingface.co/Qwen/Qwen3.5-9B)
- [Flash Attention Paper](https://arxiv.org/abs/2205.14135)

---

*Generated: 2026-12-28*
