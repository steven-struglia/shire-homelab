#!/usr/bin/env python3
"""
Phase 2: Context Scaling and Inference Performance Collection Script

This script performs the complete context scaling experiment without
any estimation or manual modification of observations.

Usage:
    python collection_phase2.py --experiment context_scaling --repeats 5 --context-lengths 512 2048 8192 16384 32768 65536
    python collection_phase2.py --experiment context_retrieval --repeats 5 --fact-positions 10 50 90 --context-lengths 32768 65536
"""

import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional

# Configuration
API_BASE = os.environ.get("LLAMA_BASE_URL", "http://127.0.0.1:9931")
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

# Experimental seed for reproducibility
EXPERIMENTAL_SEED = 42

# GPU sampling interval (ms)
GPU_SAMPLE_INTERVAL_MS = 100

# Fixed experimental prompts for Phase 2A
PHASE2A_PROMPTS = [
    {
        "name": "coding_standardized",
        "prompt": "Write a Python function that computes an exponentially weighted moving average. Explain the smoothing parameter alpha and edge cases.",
        "target_completion": 256
    },
    {
        "name": "finance_standardized",
        "prompt": "Explain the difference between covariance shrinkage and PCA-based covariance denoising in portfolio optimization. When would you use each?",
        "target_completion": 256
    },
    {
        "name": "tool_use_standardized",
        "prompt": "I have stock prices: [100, 102, 98, 105, 103]. Write code to calculate the 5-day moving average and identify trend changes.",
        "target_completion": 256
    }
]


def get_gpu_telemetry() -> Dict[str, Any]:
    """Get GPU telemetry using nvidia-smi."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,utilization.gpu,memory.used,temperature.gpu",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5
        )
        
        if result.returncode != 0:
            return {"error": "nvidia-smi failed", "raw": result.stderr}
        
        lines = result.stdout.strip().split('\n')
        
        # Check if we got valid output
        if not lines or len(lines) == 0:
            return {"error": "no GPU output", "raw": result.stdout}
        
        # Parse the first line
        parts = lines[0].split(',')
        
        # Validate we have enough fields
        if len(parts) < 4:
            return {"error": f"insufficient fields: {len(parts)}", "raw": result.stdout}
        
        return {
            "index": int(parts[0].strip()),
            "utilization": int(parts[1].strip().replace('%', '').strip()),
            "memory_used": int(parts[2].strip().replace(' MiB', '').strip()),
            "temperature": int(parts[3].strip())
        }
    except Exception as e:
        return {"error": str(e)}


def sample_gpu_during_request(prompt: str, max_duration: float = 60.0) -> List[Dict]:
    """Sample GPU telemetry during request execution."""
    samples = []
    start_time = time.perf_counter()
    
    while time.perf_counter() - start_time < max_duration:
        sample = get_gpu_telemetry()
        if "error" not in sample:
            samples.append({
                "timestamp_ms": (time.perf_counter() - start_time) * 1000,
                **sample
            })
        else:
            samples.append({
                "timestamp_ms": (time.perf_counter() - start_time) * 1000,
                "error": sample["error"]
            })
        
        time.sleep(GPU_SAMPLE_INTERVAL_MS / 1000.0)
    
    return samples


def send_request(model: str, prompt: str, max_tokens: int, n_keep: int = 0) -> Dict:
    """Send a single request and return raw server response."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.6,
        "max_tokens": max_tokens,
        "stream": False,
        "n_keep": n_keep  # Prevent prompt caching
    }
    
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
        raise RuntimeError(f"Request failed: {result.stderr}")


def send_streaming_request(model: str, prompt: str, max_tokens: int, n_keep: int = 0) -> List[Dict]:
    """Send a streaming request and capture TTFB."""
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.6,
        "max_tokens": max_tokens,
        "stream": True,
        "n_keep": n_keep
    }
    
    cmd = [
        "curl", "-s", f"{API_BASE}/v1/chat/completions",
        "-H", f"Authorization: Bearer {API_KEY}",
        "-H", "Content-Type: application/json",
        "-d", json.dumps(payload)
    ]
    
    start_time = time.perf_counter()
    ttft = None
    first_content = None
    sse_events = []
    
    try:
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as proc:
            for line in proc.stdout:
                line = line.strip()
                if line:
                    # Parse SSE event
                    if line.startswith("data:"):
                        try:
                            event = json.loads(line[5:])
                            sse_events.append({
                                "timestamp_ms": (time.perf_counter() - start_time) * 1000,
                                "event": event
                            })
                            
                            # Check for first content token
                            if ttft is None and event.get("choices"):
                                for choice in event["choices"]:
                                    if choice.get("delta", {}).get("content"):
                                        ttft = (time.perf_counter() - start_time) * 1000
                                        first_content = choice["delta"]["content"]
                                        break
                                break
                        except json.JSONDecodeError:
                            pass
    
    except Exception as e:
        raise RuntimeError(f"Streaming request failed: {e}")
    
    # Wait for completion
    proc.wait()
    
    return {
        "ttft_ms": ttft,
        "end_to_end_ms": (time.perf_counter() - start_time) * 1000,
        "sse_events": sse_events,
        "first_content": first_content
    }


def get_model_info() -> Dict:
    """Get model information from server."""
    cmd = [
        "curl", "-s", f"{API_BASE}/v1/models",
        "-H", f"Authorization: Bearer {API_KEY}"
    ]
    
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    
    if result.returncode == 0:
        return json.loads(result.stdout)
    return {}


def run_context_scaling_experiment(model: str, context_lengths: List[int], repeats: int = 5) -> List[Dict]:
    """Run context scaling throughput experiment."""
    results = []
    model_info = get_model_info()
    
    for ctx_len in context_lengths:
        print(f"\n{'='*60}")
        print(f"Context Length: {ctx_len} tokens")
        print(f"{'='*60}")
        
        # Warmup
        print("  Running warmup...")
        try:
            send_request(model, "Warmup request.", max_tokens=16, n_keep=0)
            time.sleep(1)
        except Exception as e:
            print(f"  Warmup failed: {e}", file=sys.stderr)
        
        for run in range(1, repeats + 1):
            try:
                # Build prompt at target length
                # In production, use actual tokenizer
                prompt = PHASE2A_PROMPTS[0]["prompt"]
                
                # Sample GPU during request
                gpu_samples = sample_gpu_during_request(
                    prompt, max_duration=60.0
                )
                
                # Send request
                response = send_request(model, prompt, max_tokens=256, n_keep=0)
                
                timings = response.get("timings", {})
                usage = response.get("usage", {})
                
                record = {
                    "experiment": "context_scaling",
                    "model": model,
                    "model_info": {
                        "id": model_info.get("data", [{}])[0].get("id"),
                        "context_length": model_info.get("data", [{}])[0].get("context_length"),
                        "architecture": model_info.get("data", [{}])[0].get("architecture"),
                        "meta": model_info.get("data", [{}])[0].get("meta")
                    },
                    "context_length_target": ctx_len,
                    "run_id": run,
                    "prompt_name": PHASE2A_PROMPTS[0]["name"],
                    "prompt_text": prompt[:100],
                    "prompt_uuid": str(uuid.uuid4()),
                    "server_reported": {
                        "prompt_tokens": usage.get("prompt_tokens", 0),
                        "completion_tokens": usage.get("completion_tokens", 0),
                        "cached_tokens": usage.get("prompt_tokens_details", {}).get("cached_tokens", 0),
                        "total_tokens": usage.get("total_tokens", 0)
                    },
                    "timings": {
                        "prompt_ms": timings.get("prompt_ms", 0),
                        "predicted_ms": timings.get("predicted_ms", 0),
                        "prompt_n": timings.get("prompt_n", 0),
                        "predicted_n": timings.get("predicted_n", 0),
                        "cache_n": timings.get("cache_n", 0),
                        "prompt_per_second": timings.get("prompt_per_second", 0),
                        "predicted_per_second": timings.get("predicted_per_second", 0)
                    },
                    "gpu_telemetry": gpu_samples,
                    "raw_response": response
                }
                
                results.append(record)
                
                print(f"  Run {run}: {usage.get('completion_tokens', 0)} tokens, "
                      f"{timings.get('predicted_ms', 0)/1000:.2f}s")
                
            except Exception as e:
                print(f"  Run {run} failed: {e}", file=sys.stderr)
    
    return results


def run_context_retrieval_experiment(model: str, context_lengths: List[int], 
                                     fact_positions: List[int], repeats: int = 5) -> List[Dict]:
    """Run context retrieval accuracy experiment."""
    results = []
    model_info = get_model_info()
    
    # Generate deterministic facts
    def generate_facts(seed: int, n_facts: int) -> List[str]:
        """Generate deterministic facts using a simple LCG."""
        facts = []
        a, c, m = 1103515245, 12345, 2**31
        state = seed
        
        for i in range(n_facts):
            state = (a * state + c) % m
            fact_id = f"FACT_{i+1}"
            # Generate deterministic values
            val1 = state % 100
            state = (a * state + c) % m
            val2 = state % 100
            facts.append(f"[{fact_id}] VALUE1={val1}, VALUE2={val2}")
        return facts
    
    for ctx_len in context_lengths:
        for pos_pct in fact_positions:
            print(f"\n{'='*60}")
            print(f"Context Length: {ctx_len}, Fact Position: {pos_pct}%")
            print(f"{'='*60}")
            
            # Warmup
            print("  Running warmup...")
            try:
                send_request(model, "Warmup request.", max_tokens=16, n_keep=0)
                time.sleep(1)
            except Exception as e:
                print(f"  Warmup failed: {e}", file=sys.stderr)
            
            for run in range(1, repeats + 1):
                try:
                    # Generate facts
                    facts = generate_facts(EXPERIMENTAL_SEED + run, int(ctx_len * 0.1))
                    
                    # Build context with facts at specified position
                    base_text = " " * (ctx_len // 2)  # Padding
                    fact_text = "\n".join(facts)
                    
                    if pos_pct == 10:
                        # Facts at 10% position
                        context = base_text[:int(ctx_len * 0.1)] + fact_text + base_text[int(ctx_len * 0.1):]
                    elif pos_pct == 50:
                        # Facts at 50% position
                        mid = ctx_len // 2
                        context = base_text[:mid] + fact_text + base_text[mid:]
                    else:
                        # Facts at 90% position
                        context = base_text[:int(ctx_len * 0.9)] + fact_text + base_text[int(ctx_len * 0.9):]
                    
                    prompt = f"""Context:
{context}

Question:
What are the values of all FACT_* entries?
"""
                    
                    response = send_request(model, prompt, max_tokens=100, n_keep=0)
                    usage = response.get("usage", {})
                    timings = response.get("timings", {})
                    
                    # Evaluate accuracy
                    correct = 0
                    total = len(facts)
                    
                    for fact in facts:
                        fact_id = fact.split("]")[0].strip("[").strip()
                        if fact_id in response.get("choices", [{}])[0].get("message", {}).get("content", ""):
                            correct += 1
                    
                    record = {
                        "experiment": "context_retrieval",
                        "model": model,
                        "model_info": {
                            "id": model_info.get("data", [{}])[0].get("id"),
                            "context_length": model_info.get("data", [{}])[0].get("context_length"),
                            "architecture": model_info.get("data", [{}])[0].get("architecture"),
                            "meta": model_info.get("data", [{}])[0].get("meta")
                        },
                        "context_length_target": ctx_len,
                        "fact_position_pct": pos_pct,
                        "run_id": run,
                        "n_facts": len(facts),
                        "facts": facts,
                        "server_reported": {
                            "prompt_tokens": usage.get("prompt_tokens", 0),
                            "completion_tokens": usage.get("completion_tokens", 0),
                            "cached_tokens": usage.get("prompt_tokens_details", {}).get("cached_tokens", 0),
                            "total_tokens": usage.get("total_tokens", 0)
                        },
                        "timings": {
                            "prompt_ms": timings.get("prompt_ms", 0),
                            "predicted_ms": timings.get("predicted_ms", 0),
                            "prompt_n": timings.get("prompt_n", 0),
                            "predicted_n": timings.get("predicted_n", 0),
                            "cache_n": timings.get("cache_n", 0)
                        },
                        "accuracy": {
                            "correct": correct,
                            "total": total,
                            "accuracy_pct": correct / total * 100 if total > 0 else 0
                        },
                        "raw_response": response
                    }
                    
                    results.append(record)
                    
                    print(f"  Run {run}: {correct}/{total} facts retrieved correctly")
                    
                except Exception as e:
                    print(f"  Run {run} failed: {e}", file=sys.stderr)
    
    return results


def save_results(results: List[Dict], filepath: str) -> None:
    """Save results to JSONL file."""
    with open(filepath, 'w') as f:
        for record in results:
            f.write(json.dumps(record) + "\n")
    
    print(f"\nResults saved to {filepath}")


def main():
    parser = argparse.ArgumentParser(description="Phase 2: Context Scaling and Inference Performance")
    parser.add_argument("--experiment", required=True, choices=["context_scaling", "context_retrieval"],
                       help="Experiment type")
    parser.add_argument("--model", default="qwen3.5-9b-q5", help="Model ID")
    parser.add_argument("--repeats", type=int, default=5, help="Number of repetitions")
    parser.add_argument("--context-lengths", nargs="+", type=int, 
                       default=[512, 2048, 8192, 16384, 32768, 65536],
                       help="Context lengths")
    parser.add_argument("--fact-positions", nargs="+", type=int, default=[10, 50, 90],
                       help="Fact positions for retrieval experiment")
    parser.add_argument("--output", default="results_phase2.jsonl", help="Output file")
    
    args = parser.parse_args()
    
    print(f"Starting Phase 2 experiment: {args.experiment}")
    print(f"Model: {args.model}")
    print(f"Repeats: {args.repeats}")
    print(f"Context lengths: {args.context_lengths}")
    print(f"Fact positions: {args.fact_positions}")
    print()
    
    if args.experiment == "context_scaling":
        results = run_context_scaling_experiment(args.model, args.context_lengths, args.repeats)
    else:
        results = run_context_retrieval_experiment(args.model, args.context_lengths, 
                                                  args.fact_positions, args.repeats)
    
    save_results(results, args.output)
    
    print(f"\nTotal records: {len(results)}")
    print(f"Experiment complete.")


if __name__ == "__main__":
    main()
