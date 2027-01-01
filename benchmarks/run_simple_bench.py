#!/usr/bin/env python3
"""
Simple inference benchmark for Qwen3.5-9B on RTX 4080.

Run this to collect basic performance metrics.
"""

import json
import subprocess
import time
from datetime import datetime
import os
import sys

API_BASE = "http://127.0.0.1:9931"
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

def run_prompt(prompt: str, n_tokens: int = 256, temp: float = 0.6):
    """Run a single prompt and return metrics from server response."""
    payload = {
        "model": "qwen3.5-9b-q5",
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "temperature": temp,
        "max_tokens": n_tokens,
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
    
    return {
        "prompt": prompt[:50],
        "prompt_tokens": response.get("usage", {}).get("prompt_tokens", 0),
        "completion_tokens": response.get("usage", {}).get("completion_tokens", 0),
        "total_tokens": response.get("usage", {}).get("total_tokens", 0),
        "prompt_ms": timings.get("prompt_ms", 0),
        "prompt_per_token_ms": timings.get("prompt_per_token_ms", 0),
        "predicted_ms": timings.get("predicted_ms", 0),
        "predicted_per_token_ms": timings.get("predicted_per_token_ms", 0),
        "cache_n": timings.get("cache_n", 0),
        "finish_reason": response.get("choices", [{}])[0].get("finish_reason", "unknown")
    }

def main():
    print("="*70)
    print("Qwen3.5-9B Inference Benchmark - RTX 4080")
    print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70)
    
    # Test 1: Simple coding task
    print("\n[1/3] Coding Task (EWM)")
    result1 = run_prompt(
        "Write a Python function that computes an exponentially weighted moving average. "
        "Explain the smoothing parameter alpha and edge cases.",
        n_tokens=256
    )
    print(f"  Prompt tokens: {result1['prompt_tokens']}")
    print(f"  Completion tokens: {result1['completion_tokens']}")
    print(f"  Prompt time: {result1['prompt_ms']/1000:.2f}s ({result1['prompt_per_token_ms']:.1f}ms/tok)")
    print(f"  Generation time: {result1['predicted_ms']/1000:.2f}s ({1000/result1['predicted_per_token_ms']:.1f} tok/s)")
    
    # Test 2: Quant finance reasoning
    print("\n[2/3] Quant Finance Reasoning")
    result2 = run_prompt(
        "Explain the difference between covariance shrinkage and PCA-based covariance denoising "
        "in portfolio optimization. When would you use each?",
        n_tokens=384
    )
    print(f"  Prompt tokens: {result2['prompt_tokens']}")
    print(f"  Completion tokens: {result2['completion_tokens']}")
    print(f"  Prompt time: {result2['prompt_ms']/1000:.2f}s ({result2['prompt_per_token_ms']:.1f}ms/tok)")
    print(f"  Generation time: {result2['predicted_ms']/1000:.2f}s ({1000/result2['predicted_per_token_ms']:.1f} tok/s)")
    
    # Test 3: Tool use
    print("\n[3/3] Tool Use (Data Analysis)")
    result3 = run_prompt(
        "I have stock prices: [100, 102, 98, 105, 103]. Write code to calculate the 5-day "
        "moving average and identify trend changes.",
        n_tokens=320
    )
    print(f"  Prompt tokens: {result3['prompt_tokens']}")
    print(f"  Completion tokens: {result3['completion_tokens']}")
    print(f"  Prompt time: {result3['prompt_ms']/1000:.2f}s ({result3['predicted_per_token_ms']:.1f}ms/tok)")
    print(f"  Generation time: {result3['predicted_ms']/1000:.2f}s ({1000/result3['predicted_per_token_ms']:.1f} tok/s)")
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    avg_prompt_ms = sum([r['prompt_per_token_ms'] for r in [result1, result2, result3]]) / 3
    avg_gen_ms = sum([r['predicted_per_token_ms'] for r in [result1, result2, result3]]) / 3
    print(f"Average prompt throughput: {1000/avg_prompt_ms:.1f} tok/s ({avg_prompt_ms:.1f}ms/tok)")
    print(f"Average generation throughput: {1000/avg_gen_ms:.1f} tok/s ({avg_gen_ms:.1f}ms/tok)")
    
    # Save results
    results = [result1, result2, result3]
    output = {
        "timestamp": datetime.now().isoformat(),
        "model": "qwen3.5-9b-q5",
        "quantization": "Q5_K_M",
        "hardware": "RTX 4080",
        "results": results
    }
    
    with open("/home/lab/projects/shire/benchmarks/results/simple_benchmark.json", "w") as f:
        json.dump(output, f, indent=2)
    
    print(f"\nResults saved to benchmarks/results/simple_benchmark.json")

if __name__ == "__main__":
    main()
