#!/usr/bin/env python3
"""
Benchmark collection script for independent reproduction.

This script performs the complete inference benchmark experiment
without any estimation or manual modification of observations.

Usage:
    LLAMA_API_KEY=<your-llama-api-key> python collection.py --model qwen3.5-9b-q5 --repeats 5
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from typing import List, Dict, Any

# Configuration - all values must be set explicitly
API_BASE = os.environ.get("LLAMA_BASE_URL", "http://127.0.0.1:9931")
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

# Test prompts - define explicitly, no inference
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

# Model configuration
DEFAULT_MODEL = os.environ.get("DEFAULT_MODEL", "qwen3.5-9b-q5")


def send_request(model: str, prompt: Dict, max_retries: int = 3) -> Dict:
    """Send a single request and return raw server response."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt['prompt']}],
        "temperature": 0.6,
        "max_tokens": prompt['n_tokens'],
        "stream": False
    }
    
    for attempt in range(max_retries):
        try:
            cmd = [
                "curl", "-s", f"{API_BASE}/v1/chat/completions",
                "-H", f"Authorization: Bearer {API_KEY}",
                "-H", "Content-Type: application/json",
                "-d", json.dumps(payload)
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
            
            if result.returncode == 0:
                return json.loads(result.stdout)
            else:
                if attempt < max_retries - 1:
                    time.sleep(1)
        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(1)
    
    raise RuntimeError(f"Request failed after {max_retries} attempts: {result.stderr}")


def run_benchmark(model: str, n_runs: int = 5, warmup: bool = True) -> List[Dict]:
    """Run full benchmark with specified number of runs."""
    results = []
    
    if warmup:
        print("Running warm-up request...")
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": "Warm-up request."}],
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
    
    for run in range(1, n_runs + 1):
        print(f"\n--- Run {run}/{n_runs} ---")
        
        for prompt in TEST_PROMPTS:
            try:
                response = send_request(model, prompt)
                
                timing = response.get("timings", {})
                usage = response.get("usage", {})
                
                record = {
                    "run_id": run,
                    "prompt_name": prompt['name'],
                    "prompt_text": prompt['prompt'][:100],
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                    "raw_response": response,  # Store full HTTP response
                    "raw_timings": timing
                }
                
                results.append(record)
                
                print(f"  {prompt['name']}: {usage.get('completion_tokens', 0)} tokens, "
                      f"{timing.get('predicted_ms', 0)/1000:.2f}s")
                
            except Exception as e:
                print(f"  ERROR in {prompt['name']}: {e}", file=sys.stderr)
    
    return results


def save_results(results: List[Dict], filepath: str) -> None:
    """Save results to JSONL file."""
    with open(filepath, 'w') as f:
        for record in results:
            f.write(json.dumps(record) + "\n")
    
    print(f"\nResults saved to {filepath}")


def main():
    parser = argparse.ArgumentParser(description="Run inference benchmarks")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model ID")
    parser.add_argument("--repeats", type=int, default=5, help="Number of runs")
    parser.add_argument("--warmup", action="store_true", default=True, help="Run warm-up")
    parser.add_argument("--output", default="raw_timings.jsonl", help="Output file")
    
    args = parser.parse_args()
    
    print(f"Starting benchmark for model: {args.model}")
    print(f"API: {API_BASE}")
    print(f"Repeats: {args.repeats}")
    print(f"Warm-up: {args.warmup}")
    print()
    
    results = run_benchmark(args.model, args.repeats, args.warmup)
    save_results(results, args.output)
    
    print(f"\nTotal records: {len(results)}")
    print("Benchmark complete.")


if __name__ == "__main__":
    main()
