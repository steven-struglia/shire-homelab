#!/usr/bin/env python3
"""
Analyze benchmark results and generate reports.
"""

import json
import os
from datetime import datetime
from typing import List, Dict, Any

def load_results(filepath: str) -> Dict:
    """Load benchmark results from JSON file."""
    with open(filepath, 'r') as f:
        return json.load(f)

def analyze_benchmarks(results: List[Dict]) -> Dict:
    """Analyze benchmark results and compute statistics."""
    if not results:
        return {"error": "No results to analyze"}
    
    prompt_throughputs = [r['prompt_per_token_ms'] for r in results]
    gen_throughputs = [r['predicted_per_token_ms'] for r in results]
    
    return {
        "model": results[0]['model'],
        "quantization": results[0]['quantization'],
        "hardware": results[0]['hardware'],
        "timestamp": results[0]['timestamp'],
        "n_runs": len(results),
        "prompt_throughput": {
            "avg_ms_per_token": sum(prompt_throughputs) / len(prompt_throughputs),
            "avg_tok_per_sec": 1000 / sum(prompt_throughputs) / len(prompt_throughputs),
            "min_ms_per_token": min(prompt_throughputs),
            "max_ms_per_token": max(prompt_throughputs)
        },
        "generation_throughput": {
            "avg_ms_per_token": sum(gen_throughputs) / len(gen_throughputs),
            "avg_tok_per_sec": 1000 / sum(gen_throughputs) / len(gen_throughputs),
            "min_ms_per_token": min(gen_throughputs),
            "max_ms_per_token": max(gen_throughputs)
        },
        "completion_tokens": [r['completion_tokens'] for r in results],
        "prompt_tokens": [r['prompt_tokens'] for r in results]
    }

def print_report(analysis: Dict):
    """Print a formatted benchmark report."""
    print("\n" + "="*60)
    print("BENCHMARK ANALYSIS REPORT")
    print("="*60)
    print(f"Model: {analysis['model']}")
    print(f"Quantization: {analysis['quantization']}")
    print(f"Hardware: {analysis['hardware']}")
    print(f"Timestamp: {analysis['timestamp']}")
    print(f"N runs: {analysis['n_runs']}")
    print("-"*60)
    print(f"Prompt Throughput: {analysis['prompt_throughput']['avg_tok_per_sec']:.1f} tok/s")
    print(f"  ({analysis['prompt_throughput']['avg_ms_per_token']:.1f} ms/tok)")
    print(f"Generation Throughput: {analysis['generation_throughput']['avg_tok_per_sec']:.1f} tok/s")
    print(f"  ({analysis['generation_throughput']['avg_ms_per_token']:.1f} ms/tok)")
    print(f"Total Completion Tokens: {sum(analysis['completion_tokens'])}")
    print("="*60)

def main():
    results_dir = "/home/lab/projects/homelab/benchmarks/results"
    
    # Load all JSONL files
    jsonl_files = [f for f in os.listdir(results_dir) if f.endswith('.jsonl')]
    
    if not jsonl_files:
        print("No benchmark results found!")
        return
    
    print(f"Found {len(jsonl_files)} benchmark files:")
    for f in jsonl_files:
        print(f"  - {f}")
    
    # Load and analyze each file
    for filename in jsonl_files[:3]:  # First 3 files
        filepath = os.path.join(results_dir, filename)
        print(f"\nAnalyzing {filename}...")
        
        results = []
        with open(filepath, 'r') as f:
            for line in f:
                results.append(json.loads(line))
        
        analysis = analyze_benchmarks(results)
        print_report(analysis)

if __name__ == "__main__":
    main()
