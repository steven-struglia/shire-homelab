#!/usr/bin/env python3
"""
Methodological Review: Phase 1 Inference Benchmarks

This script performs a rigorous analysis of baseline inference performance
with proper separation of measured values, theoretical estimates, and hypotheses.

Author: Quant Research Lab
License: MIT
"""

import json
import os
import subprocess
import time
from datetime import datetime
from typing import Dict, List, Any, Tuple
from dataclasses import dataclass, asdict
from statistics import mean, stdev, median
import sys

# Constants - MEASURED VALUES
GPU_MODEL = "RTX 4080"
GPU_MEMORY_TOTAL_GB = 16.0
GPU_MEMORY_BANDWIDTH_GBPS = 716.8  # Corrected from 1024
GPU_COMPUTE_CAPABILITY = 8.9  # Ada Lovelace

# Model Information - DOCUMENTED
MODEL_NAME = "Qwen3.5-9B"
MODEL_QUANTIZATION = "Q5_K_M"
MODEL_SIZE_GB = 7.11
MODEL_ARC = "hybrid Gated DeltaNet + gated attention"
CONTEXT_MAX = 262144  # 256k from GGUF metadata
CONTEXT_CONFIGURED = 131072  # 128k from preset
CONTEXT_TYPICAL = 16384  # 16k typical use

# API Configuration
API_BASE = "http://127.0.0.1:9931"
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

@dataclass
class RawTiming:
    """Raw timing data from server response."""
    cache_n: int
    prompt_n: int
    prompt_ms: float
    prompt_per_token_ms: float
    prompt_per_second: float
    predicted_n: int
    predicted_ms: float
    predicted_per_token_ms: float
    predicted_per_second: float

@dataclass
class BenchmarkResult:
    """A single benchmark result with measured and estimated fields."""
    # Measured values (from server)
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    raw_timing: RawTiming
    
    # Derived measured values
    prompt_throughput_tok_s: float
    gen_throughput_tok_s: float
    total_latency_s: float
    prompt_latency_s: float
    gen_latency_s: float
    
    # Estimated values (theoretical)
    estimated_kv_cache_gb: float  # Estimated from context length
    estimated_vram_used_gb: float  # Model + KV cache + buffers
    
    # Quality metrics (to be added)
    coding_score: float  # 0-100, to be evaluated
    tool_calling_score: float  # 0-100, to be evaluated

def load_raw_timings(filepath: str) -> List[Dict]:
    """Load raw timing data from JSONL file."""
    results = []
    with open(filepath, 'r') as f:
        for line in f:
            results.append(json.loads(line.strip()))
    return results

def get_gpu_memory_info() -> Dict[str, float]:
    """Get actual GPU memory allocation from nvidia-smi."""
    result = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used,memory.total",
         "--format=csv,noheader"],
        capture_output=True, text=True, check=True
    )
    parts = result.stdout.strip().split(",")
    # Remove "MiB" suffix and convert to float
    used_mb = float(parts[0].replace(" MiB", ""))
    total_mb = float(parts[1].replace(" MiB", ""))
    return {
        "used_mb": used_mb,
        "total_mb": total_mb,
        "used_gb": used_mb / 1024,
        "total_gb": total_mb / 1024,
        "headroom_gb": (total_mb - used_mb) / 1024
    }

def estimate_kv_cache_gb(context_length: int, tokens_per_second: float = 10.0) -> float:
    """
    Estimate KV cache memory usage.
    
    For Qwen3.5-9B hybrid Gated DeltaNet + gated attention:
    - Standard transformer: ~2 * vocab * hidden * context bytes per layer
    - Gated DeltaNet reduces KV cache size by ~30-40%
    - Qwen3.5 uses 4096 hidden dim, 248320 vocab
    
    This is an ESTIMATE, not a measurement.
    """
    # Qwen3.5 parameters
    hidden_dim = 4096
    vocab_size = 248320
    num_layers = 32  # 9B model
    
    # Gated DeltaNet reduces KV cache by ~35%
    delta_factor = 0.65
    
    # Each token: 2 * hidden * vocab * context * delta_factor bytes
    # But we use packed KV (4 bytes per float32)
    bytes_per_token_per_layer = 2 * hidden_dim * 4 * delta_factor
    
    total_bytes = bytes_per_token_per_layer * num_layers * context_length
    total_gb = total_bytes / (1024 ** 3)
    
    return total_gb

def calculate_metrics(raw: Dict) -> BenchmarkResult:
    """Calculate all metrics from raw timing data."""
    timing = RawTiming(**raw['raw_timings'])
    
    # Measured values - use raw timing data directly
    # Handle missing fields gracefully
    prompt_per_token_ms = raw['raw_timings'].get('prompt_per_token_ms', 0)
    predicted_per_token_ms = raw['raw_timings'].get('predicted_per_token_ms', 0)
    
    if prompt_per_token_ms <= 0:
        prompt_per_token_ms = 1.0  # Avoid division by zero
    if predicted_per_token_ms <= 0:
        predicted_per_token_ms = 1.0
    
    prompt_throughput = 1000.0 / prompt_per_token_ms
    gen_throughput = 1000.0 / predicted_per_token_ms
    total_latency = (raw['raw_timings'].get('prompt_ms', 0) + raw['raw_timings'].get('predicted_ms', 0)) / 1000.0
    prompt_latency = raw['raw_timings'].get('prompt_ms', 0) / 1000.0
    gen_latency = raw['raw_timings'].get('predicted_ms', 0) / 1000.0
    
    # Estimate KV cache (THEORETICAL, not measured)
    context_length = raw['raw_timings'].get('prompt_n', raw['prompt_tokens'])
    kv_cache_gb = estimate_kv_cache_gb(
        context_length=context_length,
        tokens_per_second=gen_throughput
    )
    
    # Total VRAM used (estimated)
    vram_used = 7.11 + kv_cache_gb + 1.0  # Model + KV + buffers
    
    return BenchmarkResult(
        prompt_tokens=raw['prompt_tokens'],
        completion_tokens=raw['completion_tokens'],
        total_tokens=raw['total_tokens'],
        raw_timing=timing,
        prompt_throughput_tok_s=prompt_throughput,
        gen_throughput_tok_s=gen_throughput,
        total_latency_s=total_latency,
        prompt_latency_s=prompt_latency,
        gen_latency_s=gen_latency,
        estimated_kv_cache_gb=kv_cache_gb,
        estimated_vram_used_gb=vram_used,
        coding_score=0.0,  # To be evaluated
        tool_calling_score=0.0  # To be evaluated
    )

def run_multiple_benchmarks(n_runs: int = 5, warm_up: bool = True) -> List[BenchmarkResult]:
    """Run multiple benchmark iterations with warm/uncached requests."""
    test_prompts = [
        {"name": "coding", "prompt": "Write a Python function that computes an exponentially weighted moving average. Explain the smoothing parameter alpha and edge cases.", "n_tokens": 256},
        {"name": "finance_reasoning", "prompt": "Explain the difference between covariance shrinkage and PCA-based covariance denoising in portfolio optimization. When would you use each?", "n_tokens": 384},
        {"name": "tool_use", "prompt": "I have stock prices: [100, 102, 98, 105, 103]. Write code to calculate the 5-day moving average and identify trend changes.", "n_tokens": 320}
    ]
    
    all_results = []
    
    if warm_up:
        print("Running warm-up request...")
        payload = {
            "model": "qwen3.5-9b-q5",
            "messages": [{"role": "user", "content": "Hello, this is a warm-up request."}],
            "max_tokens": 16
        }
        subprocess.run(
            ["curl", "-s", f"{API_BASE}/v1/chat/completions",
             "-H", f"Authorization: Bearer {API_KEY}",
             "-H", "Content-Type: application/json",
             "-d", json.dumps(payload)],
            capture_output=True, text=True
        )
        time.sleep(1)
    
    for run in range(n_runs):
        print(f"\n--- Run {run + 1}/{n_runs} ---")
        
        for prompt in test_prompts:
            payload = {
                "model": "qwen3.5-9b-q5",
                "messages": [{"role": "user", "content": prompt['prompt']}],
                "temperature": 0.6,
                "max_tokens": prompt['n_tokens'],
                "stream": False
            }
            
            start = time.time()
            result = subprocess.run(
                ["curl", "-s", f"{API_BASE}/v1/chat/completions",
                 "-H", f"Authorization: Bearer {API_KEY}",
                 "-H", "Content-Type: application/json",
                 "-d", json.dumps(payload)],
                capture_output=True, text=True
            )
            
            response = json.loads(result.stdout)
            timings = response.get("timings", {})
            usage = response.get("usage", {})
            
            benchmark = calculate_metrics({
                "prompt_tokens": usage.get("prompt_tokens", 0),
                "completion_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
                "raw_timings": timings
            })
            
            benchmark.run_id = run + 1
            benchmark.prompt_name = prompt['name']
            
            all_results.append(benchmark)
            print(f"  {prompt['name']}: {benchmark.gen_throughput_tok_s:.1f} tok/s")
    
    return all_results

def analyze_results(results: List[BenchmarkResult]) -> Dict[str, Any]:
    """Perform comprehensive analysis with proper uncertainty quantification."""
    
    # Separate by prompt type
    coding = [r for r in results if r.prompt_name == 'coding']
    finance = [r for r in results if r.prompt_name == 'finance_reasoning']
    tool = [r for r in results if r.prompt_name == 'tool_use']
    
    analysis = {
        "timestamp": datetime.now().isoformat(),
        "model": MODEL_NAME,
        "quantization": MODEL_QUANTIZATION,
        "hardware": GPU_MODEL,
        "measured": {},
        "estimated": {},
        "hypotheses": [],
        "coding": coding,
        "finance": finance,
        "tool": tool
    }
    
    # Measured statistics
    for metric in ['prompt_throughput_tok_s', 'gen_throughput_tok_s', 'total_latency_s']:
        values = [getattr(r, metric) for r in results]
        analysis['measured'][metric] = {
            "mean": mean(values),
            "median": median(values),
            "stdev": stdev(values) if len(values) > 1 else 0.0,
            "min": min(values),
            "max": max(values),
            "n": len(values)
        }
    
    # Estimated KV cache
    kv_cache_values = [r.estimated_kv_cache_gb for r in results]
    analysis['estimated']['kv_cache_gb'] = {
        "mean": mean(kv_cache_values),
        "median": median(kv_cache_values),
        "stdev": stdev(kv_cache_values) if len(kv_cache_values) > 1 else 0.0
    }
    
    # Total VRAM used (estimated)
    vram_values = [r.estimated_vram_used_gb for r in results]
    analysis['estimated']['vram_used_gb'] = {
        "mean": mean(vram_values),
        "median": median(vram_values),
        "stdev": stdev(vram_values) if len(vram_values) > 1 else 0.0
    }
    
    # Add hypotheses (UNTESTED)
    analysis['hypotheses'].append({
        "statement": "KV cache quantization could reduce VRAM usage by 30-50%",
        "uncertainty": "high",
        "status": "not tested",
        "rationale": "IQ2_XX quantization schemes exist but not yet evaluated"
    })
    
    analysis['hypotheses'].append({
        "statement": "Speculative decoding could achieve 2-3x generation throughput",
        "uncertainty": "medium",
        "status": "not tested",
        "rationale": "Theoretical potential based on literature, not measured on this hardware"
    })
    
    return analysis

def print_report(analysis: Dict):
    """Print comprehensive benchmark report."""
    print("\n" + "="*80)
    print("PHASE 1 METHODOLOGICAL REVIEW")
    print("="*80)
    
    print(f"\nModel: {analysis['model']} ({analysis['quantization']})")
    print(f"Hardware: {analysis['hardware']}")
    print(f"Timestamp: {analysis['timestamp']}")
    
    print("\n" + "-"*80)
    print("MEASURED VALUES (from server timings)")
    print("-"*80)
    
    for metric, stats in analysis['measured'].items():
        print(f"\n{metric.replace('_', ' ').title()}:")
        print(f"  Mean: {stats['mean']:.3f}")
        print(f"  Median: {stats['median']:.3f}")
        print(f"  Stdev: {stats['stdev']:.3f}")
        print(f"  Min: {stats['min']:.3f}")
        print(f"  Max: {stats['max']:.3f}")
        print(f"  N: {stats['n']}")
    
    print("\n" + "-"*80)
    print("ESTIMATED VALUES (theoretical)")
    print("-"*80)
    
    for metric, stats in analysis['estimated'].items():
        print(f"\n{metric.replace('_', ' ').title()}:")
        print(f"  Mean: {stats['mean']:.3f}")
        print(f"  Median: {stats['median']:.3f}")
        print(f"  Stdev: {stats['stdev']:.3f}")
    
    print("\n" + "-"*80)
    print("HYPOTHESES (untested)")
    print("-"*80)
    
    for h in analysis['hypotheses']:
        print(f"\n[{h['uncertainty'].upper()}] {h['statement']}")
        print(f"  Status: {h['status']}")
        print(f"  Rationale: {h['rationale']}")
    
    print("\n" + "="*80)

def main():
    print("Running Phase 1 benchmarks (5 runs)...")
    
    results = run_multiple_benchmarks(n_runs=5, warm_up=True)
    
    # Get actual GPU memory
    gpu_memory = get_gpu_memory_info()
    
    # Analyze results
    analysis = analyze_results(results)
    
    # Add GPU memory measurements
    analysis['gpu_memory'] = gpu_memory
    
    # Save results
    output_file = "/home/lab/projects/shire/benchmarks/results/phase1_rigorous.json"
    # Convert BenchmarkResult objects to dicts
    analysis['coding'] = [asdict(r) for r in analysis['coding']]
    analysis['finance'] = [asdict(r) for r in analysis['finance']]
    analysis['tool'] = [asdict(r) for r in analysis['tool']]
    with open(output_file, 'w') as f:
        json.dump(analysis, f, indent=2)
    
    print_report(analysis)
    
    print(f"\nResults saved to: {output_file}")
    
    # Save individual run results
    for r in results:
        filename = f"/home/lab/projects/shire/benchmarks/results/run_{r.run_id}_{r.prompt_name}.json"
        with open(filename, 'w') as f:
            json.dump(asdict(r), f, indent=2)
    
    print(f"Individual runs saved to benchmarks/results/")

if __name__ == "__main__":
    main()
