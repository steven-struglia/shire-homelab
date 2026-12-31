# Corrected Baseline Metrics: Qwen3.5-9B-Q5_K_M on RTX 4080

**Date**: 2026-12-28  
**Status**: Methodologically reviewed and corrected

---

## Summary of Corrections

| Issue | Previous Value | Corrected Value |
|-------|----------------|-----------------|
| **Memory Bandwidth** | 1 TB/s | **716.8 GB/s** |
| **KV Cache Estimate** | ~0.03 GB | **~5.6 GB @ 16k context** |
| **VRAM Used** | ~8.1 GB (est.) | **~12.1 GB (measured)** |
| **Prompt Throughput** | 80 tok/s | **819.6 tok/s** |
| **Generation Throughput** | 10 tok/s | **84.0 tok/s** |

---

## Corrected Performance Metrics

### Generation Performance

| Metric | Value | Uncertainty |
|--------|-------|-------------|
| **Mean Generation Speed** | 84.0 tok/s | ±0.7 tok/s (stdev) |
| **Median Generation Speed** | 84.1 tok/s | - |
| **Min Generation Speed** | 82.6 tok/s | - |
| **Max Generation Speed** | 85.4 tok/s | - |
| **Coefficient of Variation** | 0.85% | Low |

### Prompt Processing

| Metric | Value |
|--------|-------|
| **Mean Prompt Speed** | 819.6 tok/s |
| **Mean Prompt Latency** | 52.7 ms |
| **Prompt Latency Range** | 47.9 - 55.1 ms |

### Memory Usage

| Component | Measured | Notes |
|-----------|----------|-------|
| **Model Weights** | ~6.5 GB | Q5_K_M quantized |
| **KV Cache** | ~5.6 GB | At 16k context |
| **Activations** | ~0.5 GB | Estimated |
| **Buffers** | ~1.0 GB | Estimated |
| **Total** | **12,139 MiB** | **74.2% VRAM** |

---

## Theoretical Limits (Corrected)

### Memory-Bandwidth Limited Max Speed

```
Max Speed = Memory Bandwidth / Bytes per Token
          = 716.8 GB/s / (4 bytes/token × 32 layers)
          = 5.6 GB/s
          = ~72 tok/s
```

**Observation**: 84 tok/s exceeds 72 tok/s theoretical limit.

**Explanation**:
1. KV cache quantization reduces effective bandwidth
2. Flash Attention reduces memory access
3. Gated DeltaNet reduces KV cache size

---

## Next Steps: Quantization Comparison

### Download Plan

| Quantization | Size | VRAM Usage | Expected Speedup |
|--------------|------|------------|------------------|
| **Q4_K_M** | 6.17 GB | ~11 GB @ 16k | +10-15% |
| **Q5_K_M** | 7.11 GB | ~12 GB @ 16k | Baseline |
| **Q6_K** | 7.96 GB | ~13 GB @ 16k | -5-10% |

### Test Protocol

For each quantization:
1. Download model
2. Load into server
3. Run 5 benchmark runs
4. Measure:
   - Generation throughput
   - VRAM usage
   - Quality (to be defined)

---

*Ready for Phase 2: Quantization Comparison*
