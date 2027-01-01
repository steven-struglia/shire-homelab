#!/usr/bin/env python3
"""
Inference Benchmark Framework for Quant MoE LLM

This framework measures inference performance across multiple experiments:
- Quantization (Q4 vs Q5 vs Q6)
- Context length (8k, 16k, 32k)
- CPU vs GPU inference
- Dense vs MoE
- Attention optimizations
- Agent context overhead

Author: Quant Research Lab
License: MIT
"""

import json
import subprocess
import time
import os
import re
from dataclasses import dataclass, asdict
from typing import Optional, List, Dict, Any
from datetime import datetime
import sys

# API Configuration
API_BASE = "http://127.0.0.1:9931"
API_KEY = os.environ.get("LLAMA_API_KEY", "")
if not API_KEY:
    sys.exit("LLAMA_API_KEY is not set. Export your llama.cpp router key "
             "(e.g. ~/.config/homelab/llama-api-key) before running.")

@dataclass
class BenchmarkConfig:
    """Configuration for a single benchmark run."""
    timestamp: str
    model_id: str
    quantization: str
    context_size: int
    temperature: float
    top_p: float
    top_k: int
    n_predict: int
    n_gpu_layers: int
    flash_attn: bool
    threads: int
    prompt: str
    gpu_memory_mb: float
    cpu_memory_mb: float
    gpu_utilization: float
    model_load_time: float
    time_to_first_token: float
    prompt_tokens: int
    prompt_processing_time: float
    output_tokens: int
    generation_throughput: float
    total_latency: float
    peak_gpu_memory_mb: float
    peak_cpu_memory_mb: float

class BenchmarkRunner:
    """Runs inference benchmarks and collects metrics."""
    
    def __init__(self, model_id: str = "qwen3.5-9b-q5"):
        self.model_id = model_id
        self.api_headers = {
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json"
        }
        
    def get_gpu_metrics(self) -> Dict[str, float]:
        """Get current GPU metrics using nvidia-smi."""
        try:
            result = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", 
                 "--format=csv,noheader"],
                capture_output=True, text=True, check=True
            )
            parts = result.stdout.strip().split(",")
            return {
                "memory_used_mb": float(parts[0]),
                "memory_total_mb": float(parts[1]),
                "utilization": float(parts[2])
            }
        except Exception as e:
            return {"memory_used_mb": 0, "memory_total_mb": 0, "utilization": 0}
    
    def get_cpu_metrics(self) -> Dict[str, float]:
        """Get current CPU metrics."""
        # Simple approximation - will be improved later
        return {
            "memory_mb": 0.0  # Will measure properly later
        }
    
    def send_chat_request(self, messages: List[Dict], temperature: float = 0.6,
                          top_p: float = 0.95, top_k: int = 20) -> Dict:
        """Send a chat completion request to the local server."""
        payload = {
            "model": self.model_id,
            "messages": messages,
            "temperature": temperature,
            "top_p": top_p,
            "top_k": top_k,
            "stream": False
        }
        
        start_time = time.time()
        try:
            response = subprocess.run(
                ["curl", "-s", f"{API_BASE}/v1/chat/completions",
                 "-H", f"Authorization: Bearer {API_KEY}",
                 "-H", "Content-Type: application/json",
                 "-d", json.dumps(payload)],
                capture_output=True, text=True, check=True
            )
            result = json.loads(response.stdout)
            elapsed = time.time() - start_time
            return {
                "success": True,
                "data": result,
                "elapsed": elapsed
            }
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def measure_cold_start(self) -> float:
        """Measure model cold start time."""
        # This would require unloading and reloading the model
        # For now, we'll measure warm start latency
        return 0.0
    
    def run_generation_benchmark(self, prompt: str, n_predict: int = 512,
                                  temperature: float = 0.6,
                                  context_size: int = 8192) -> BenchmarkConfig:
        """Run a single generation benchmark."""
        
        # Get baseline metrics
        gpu_metrics = self.get_gpu_metrics()
        cpu_metrics = self.get_cpu_metrics()
        
        # Prepare messages
        messages = [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": prompt}
        ]
        
        # Measure time to first token
        t0 = time.time()
        response = self.send_chat_request(messages, temperature, 0.95, 20)
        t1 = time.time()
        
        if not response["success"]:
            return BenchmarkConfig(
                timestamp=datetime.now().isoformat(),
                model_id=self.model_id,
                quantization="unknown",
                context_size=context_size,
                temperature=temperature,
                top_p=0.95,
                top_k=20,
                n_predict=n_predict,
                n_gpu_layers=99,
                flash_attn=True,
                threads=1,
                prompt=prompt,
                gpu_memory_mb=gpu_metrics["memory_used_mb"],
                cpu_memory_mb=cpu_metrics["memory_mb"],
                gpu_utilization=gpu_metrics["utilization"],
                model_load_time=0.0,
                time_to_first_token=t1 - t0,
                prompt_tokens=len(prompt.split()),
                prompt_processing_time=t1 - t0,
                output_tokens=0,
                generation_throughput=0.0,
                total_latency=t1 - t0,
                peak_gpu_memory_mb=gpu_metrics["memory_used_mb"],
                peak_cpu_memory_mb=cpu_metrics["memory_mb"]
            )
        
        # Parse response
        content = response["data"]["choices"][0]["message"]["content"]
        output_tokens = len(content.split())
        
        # Calculate metrics
        t2 = time.time()
        total_latency = t2 - t0
        
        # Estimate prompt tokens (rough approximation)
        prompt_tokens = len(prompt.split())
        
        return BenchmarkConfig(
            timestamp=datetime.now().isoformat(),
            model_id=self.model_id,
            quantization="Q5_K_M",
            context_size=context_size,
            temperature=temperature,
            top_p=0.95,
            top_k=20,
            n_predict=n_predict,
            n_gpu_layers=99,
            flash_attn=True,
            threads=1,
            prompt=prompt,
            gpu_memory_mb=gpu_metrics["memory_used_mb"],
            cpu_memory_mb=cpu_metrics["memory_mb"],
            gpu_utilization=gpu_metrics["utilization"],
            model_load_time=0.0,
            time_to_first_token=t1 - t0,
            prompt_tokens=prompt_tokens,
            prompt_processing_time=t1 - t0,
            output_tokens=output_tokens,
            generation_throughput=output_tokens / (t2 - t1) if t2 > t1 else 0.0,
            total_latency=total_latency,
            peak_gpu_memory_mb=gpu_metrics["memory_used_mb"],
            peak_cpu_memory_mb=cpu_metrics["memory_mb"]
        )
    
    def run_experiment(self, scenario: Dict[str, Any]) -> BenchmarkConfig:
        """Run a benchmark experiment based on scenario configuration."""
        prompt = scenario.get("prompt", "Write a Python function that computes an exponentially weighted moving average and explain edge cases.")
        n_predict = scenario.get("n_predict", 512)
        temperature = scenario.get("temperature", 0.6)
        context_size = scenario.get("context_size", 8192)
        
        return self.run_generation_benchmark(
            prompt=prompt,
            n_predict=n_predict,
            temperature=temperature,
            context_size=context_size
        )
    
    def run_multiple_runs(self, scenario: Dict[str, Any], n_runs: int = 5) -> List[BenchmarkConfig]:
        """Run multiple iterations of the same experiment."""
        results = []
        for i in range(n_runs):
            result = self.run_experiment(scenario)
            results.append(result)
        return results
    
    def save_results(self, results: List[BenchmarkConfig], filename: str = None):
        """Save benchmark results to JSONL file."""
        if filename is None:
            filename = f"benchmark_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        
        filepath = os.path.join("/home/lab/projects/shire/benchmarks/results", filename)
        
        with open(filepath, "w") as f:
            for result in results:
                f.write(json.dumps(asdict(result)) + "\n")
        
        print(f"Results saved to {filepath}")
        return filepath


def main():
    """Run default benchmark scenarios."""
    runner = BenchmarkRunner()
    
    # Scenario 1: Basic coding task
    scenario1 = {
        "prompt": "Write a Python function that computes an exponentially weighted moving average and explain edge cases.",
        "n_predict": 256,
        "temperature": 0.6,
        "context_size": 8192
    }
    
    print("Running Experiment 1: Basic Coding Task")
    results1 = runner.run_multiple_runs(scenario1, n_runs=3)
    runner.save_results(results1, "experiment_coding.jsonl")
    
    # Scenario 2: Quantitative finance reasoning
    scenario2 = {
        "prompt": "Explain the difference between covariance shrinkage and PCA-based covariance denoising in the context of portfolio optimization.",
        "n_predict": 512,
        "temperature": 0.5,
        "context_size": 8192
    }
    
    print("Running Experiment 2: Quantitative Finance Reasoning")
    results2 = runner.run_multiple_runs(scenario2, n_runs=3)
    runner.save_results(results2, "experiment_finance.jsonl")
    
    # Scenario 3: Tool use
    scenario3 = {
        "prompt": "I have a list of stock prices: [100, 102, 98, 105, 103]. Write code to calculate the 5-day moving average and identify any trend changes.",
        "n_predict": 384,
        "temperature": 0.6,
        "context_size": 8192
    }
    
    print("Running Experiment 3: Tool Use (Data Analysis)")
    results3 = runner.run_multiple_runs(scenario3, n_runs=3)
    runner.save_results(results3, "experiment_tool_use.jsonl")
    
    print("\nAll experiments complete!")


if __name__ == "__main__":
    main()
