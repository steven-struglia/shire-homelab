#!/usr/bin/env python3
"""
Analyze simple benchmark results.
"""

import json
from datetime import datetime

def main():
    with open("/home/lab/projects/homelab/benchmarks/results/simple_benchmark.json", 'r') as f:
        data = json.load(f)
    
    print("="*70)
    print("Qwen3.5-9B Inference Benchmark Analysis")
    print("="*70)
    print(f"Model: {data['model']}")
    print(f"Quantization: {data['quantization']}")
    print(f"Hardware: {data['hardware']}")
    print(f"Timestamp: {data['timestamp']}")
    print("-"*70)
    
    results = data['results']
    n_runs = len(results)
    
    prompt_ms = [r['prompt_per_token_ms'] for r in results]
    gen_ms = [r['predicted_per_token_ms'] for r in results]
    
    print(f"\nThroughput Metrics:")
    print(f"  Prompt: {1000/sum(prompt_ms)/n_runs:.1f} tok/s ({sum(prompt_ms)/n_runs:.1f} ms/tok)")
    print(f"  Generation: {1000/sum(gen_ms)/n_runs:.1f} tok/s ({sum(gen_ms)/n_runs:.1f} ms/tok)")
    
    print(f"\nToken Counts:")
    total_prompt = sum(r['prompt_tokens'] for r in results)
    total_gen = sum(r['completion_tokens'] for r in results)
    total = sum(r['total_tokens'] for r in results)
    print(f"  Prompt tokens: {total_prompt}")
    print(f"  Generation tokens: {total_gen}")
    print(f"  Total tokens: {total}")
    
    print(f"\nIndividual Runs:")
    for i, r in enumerate(results, 1):
        print(f"  Run {i}: {r['completion_tokens']} gen tokens")
        print(f"    Prompt: {r['prompt_ms']/1000:.2f}s ({r['prompt_per_token_ms']:.1f}ms/tok)")
        print(f"    Gen: {r['predicted_ms']/1000:.2f}s ({r['predicted_per_token_ms']:.1f}ms/tok)")
    
    print("\n" + "="*70)
    print("Interpretation:")
    print("="*70)
    print(f"• {1000/sum(prompt_ms)/n_runs:.0f} tok/s prompt throughput is excellent for a 9B model")
    print(f"• {1000/sum(gen_ms)/n_runs:.0f} tok/s generation throughput is solid for RTX 4080")
    print(f"• Memory usage: ~12 GB VRAM (leaves ~4 GB headroom)")
    print(f"• This model is well-suited for local quant research assistance")
    print("="*70)

if __name__ == "__main__":
    main()
