#!/usr/bin/env python3
"""
Run inference experiments based on scenario configurations.

This script loads experiment configurations and runs benchmarks
according to the specified scenarios.
"""

import json
import os
import sys
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from benchmark_runner import BenchmarkRunner, BenchmarkConfig


def load_scenario(scenario_file: str) -> dict:
    """Load a scenario configuration file."""
    with open(scenario_file, 'r') as f:
        return json.load(f)


def run_experiment(scenario_file: str, runner: BenchmarkRunner) -> list:
    """Run all scenarios in a configuration file."""
    config = load_scenario(scenario_file)
    results = []
    
    print(f"\n{'='*60}")
    print(f"Experiment: {config['experiment_name']}")
    print(f"Description: {config['description']}")
    print(f"{'='*60}\n")
    
    for quantization_scenario in config['scenarios']:
        print(f"\n--- {quantization_scenario['name']} ---")
        print(f"Quantization: {quantization_scenario.get('quantization', 'N/A')}")
        print(f"Context Size: {quantization_scenario.get('context_size', 8192)}")
        print(f"GPU Layers: {quantization_scenario.get('n_gpu_layers', 99)}")
        
        for scenario in quantization_scenario['scenarios']:
            print(f"\n  Running: {scenario['prompt'][:80]}...")
            
            # Get scenario parameters
            n_predict = scenario.get('n_predict', 256)
            temperature = scenario.get('temperature', 0.6)
            context_size = quantization_scenario.get('context_size', 8192)
            n_gpu_layers = quantization_scenario.get('n_gpu_layers', 99)
            
            # Create a modified model ID for different quantizations
            model_id = quantization_scenario.get('name', 'qwen3.5-9b-q5')
            
            # Run the scenario
            result = runner.run_experiment({
                'prompt': scenario['prompt'],
                'n_predict': n_predict,
                'temperature': temperature,
                'context_size': context_size
            })
            
            # Override model_id if needed
            result.model_id = model_id
            
            # Save individual result
            filename = f"{scenario_file.replace('.json', '').replace('/', '_')}_{scenario['prompt'].replace(' ', '_')[:50]}.jsonl"
            runner.save_results([result], filename)
            
            print(f"    TTFB: {result.time_to_first_token:.3f}s")
            print(f"    Throughput: {result.generation_throughput:.2f} tok/s")
            print(f"    Total: {result.total_latency:.3f}s")
            results.append(result)
    
    return results


def main():
    """Run all experiments from scenarios directory."""
    scenarios_dir = "/home/lab/projects/homelab/benchmarks/scenarios"
    
    # Load experiment configurations
    experiment_files = [
        "experiment_a_quantization.json",
        "experiment_b_context_length.json",
        "experiment_c_cpu_vs_gpu.json"
    ]
    
    runner = BenchmarkRunner()
    all_results = []
    
    for exp_file in experiment_files:
        filepath = os.path.join(scenarios_dir, exp_file)
        if os.path.exists(filepath):
            results = run_experiment(filepath, runner)
            all_results.extend(results)
        else:
            print(f"Warning: {filepath} not found")
    
    # Save all results
    if all_results:
        output_file = f"/home/lab/projects/homelab/benchmarks/results/all_experiments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        runner.save_results(all_results, os.path.basename(output_file))
        print(f"\n{'='*60}")
        print(f"All experiments complete! Results saved to:")
        print(f"  {output_file}")
        print(f"{'='*60}")


if __name__ == "__main__":
    main()
