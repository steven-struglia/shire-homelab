#!/usr/bin/env python3
"""
Experiment A: Quantization Comparison

Compare Q4_K_M, Q5_K_M, and Q6_K quantizations on Qwen3.5-9B.

Quantization sizes:
- Q4_K_M: ~6.17 GB (4-bit, medium precision)
- Q5_K_M: ~7.11 GB (5-bit, medium precision) - CURRENT
- Q6_K: ~7.96 GB (6-bit, higher precision)
"""

import json
import subprocess
import os
from datetime import datetime
import sys

API_BASE = "http://127.0.0.1:9931"
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

QUANTIZATIONS = [
    {"name": "Q4_K_M", "expected_size_gb": 6.17, "hf_repo": "bartowski/Qwen_Qwen3.5-9B-GGUF", "file": "Qwen_Qwen3.5-9B-Q4_K_M.gguf"},
    {"name": "Q5_K_M", "expected_size_gb": 7.11, "hf_repo": "bartowski/Qwen_Qwen3.5-9B-GGUF", "file": "Qwen_Qwen3.5-9B-Q5_K_M.gguf"},
    {"name": "Q6_K", "expected_size_gb": 7.96, "hf_repo": "bartowski/Qwen_Qwen3.5-9B-GGUF", "file": "Qwen_Qwen3.5-9B-Q6_K.gguf"},
]

TEST_PROMPTS = [
    {
        "name": "coding",
        "prompt": "Write a Python function that computes an exponentially weighted moving average. Explain the smoothing parameter alpha and edge cases.",
        "n_tokens": 256
    },
    {
        "name": "finance_reasoning",
        "prompt": "Explain the difference between covariance shrinkage and PCA-based covariance denoising in portfolio optimization. When would you use each?",
        "n_tokens": 384
    },
    {
        "name": "tool_use",
        "prompt": "I have stock prices: [100, 102, 98, 105, 103]. Write code to calculate the 5-day moving average and identify trend changes.",
        "n_tokens": 320
    }
]

def download_model(quant: dict, models_dir: str = "/home/lab/models"):
    """Download a model quantization from Hugging Face."""
    print(f"\nDownloading {quant['name']}...")
    
    # Model ID format for llama.cpp router
    model_id = f"{quant['hf_repo']}/{quant['file']}"
    
    # Create models directory if it doesn't exist
    os.makedirs(models_dir, exist_ok=True)
    
    # Use llama.cpp download command
    cmd = [
        "llama", "download",
        "-o", models_dir,
        "-y",  # skip confirmation
        model_id
    ]
    
    print(f"  Command: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        if result.returncode == 0:
            print(f"  ✓ Downloaded {quant['name']}")
            return True
        else:
            print(f"  ✗ Download failed: {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        print(f"  ✗ Download timed out")
        return False
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False

def load_model(quant_name: str, server_port: int = 9931):
    """Load a model into the llama.cpp server."""
    print(f"\nLoading {quant_name} into server...")
    
    # This would require restarting the server with the new model
    # For now, we'll just note the model name
    print(f"  Model: {quant_name}")
    print(f"  Expected size: {quant['expected_size_gb']} GB")
    return True

def run_benchmark(model_id: str, prompt: dict):
    """Run a benchmark for a given prompt."""
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt['prompt']}],
        "temperature": 0.6,
        "max_tokens": prompt['n_tokens'],
        "stream": False
    }
    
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
        "prompt": prompt['prompt'][:50],
        "prompt_tokens": response.get("usage", {}).get("prompt_tokens", 0),
        "completion_tokens": response.get("usage", {}).get("completion_tokens", 0),
        "prompt_ms": timings.get("prompt_ms", 0),
        "predicted_ms": timings.get("predicted_ms", 0),
        "predicted_per_token_ms": timings.get("predicted_per_token_ms", 0)
    }

def main():
    print("="*70)
    print("Experiment A: Quantization Comparison")
    print("="*70)
    
    # For now, just run benchmarks on Q5_K_M
    print("\nRunning benchmarks on Q5_K_M (current)...")
    
    results = []
    for prompt in TEST_PROMPTS:
        print(f"\n  Testing: {prompt['name']}")
        benchmark = run_benchmark("qwen3.5-9b-q5", prompt)
        benchmark['quantization'] = 'Q5_K_M'
        benchmark['prompt_name'] = prompt['name']
        results.append(benchmark)
        print(f"    Prompt: {benchmark['prompt_tokens']} tokens, {benchmark['prompt_ms']/1000:.2f}s")
        print(f"    Gen: {benchmark['completion_tokens']} tokens, {benchmark['predicted_ms']/1000:.2f}s")
        print(f"    Throughput: {1000/benchmark['predicted_per_token_ms']:.1f} tok/s")
    
    # Save results
    output = {
        "experiment": "quantization_comparison",
        "timestamp": datetime.now().isoformat(),
        "quantization": "Q5_K_M",
        "hardware": "RTX 4080",
        "results": results
    }
    
    with open("/home/lab/projects/shire/benchmarks/results/quantization_q5.json", "w") as f:
        json.dump(output, f, indent=2)
    
    print(f"\nResults saved to benchmarks/results/quantization_q5.json")
    
    print("\n" + "="*70)
    print("Next Steps:")
    print("="*70)
    print("1. Download Q4_K_M (~6.17 GB) and run same benchmarks")
    print("2. Download Q6_K (~7.96 GB) and run same benchmarks")
    print("3. Compare quality scores and throughput")
    print("="*70)

if __name__ == "__main__":
    main()
