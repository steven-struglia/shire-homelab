#!/usr/bin/env python3
"""
Deterministic statistics computation from raw inference benchmark data.

This script computes descriptive statistics directly from raw measurements
without any estimation or inference. All values are derived from the
provided JSONL file.

Usage:
    python statistics_computation.py <input.jsonl>
"""

import json
import os
import sys
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from statistics import mean, median, stdev, variance


@dataclass
class TimingMetrics:
    """Timing metrics for a single run."""
    run_id: int
    prompt_name: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    prompt_ms: float
    completion_ms: float
    prompt_per_token_ms: float
    completion_per_token_ms: float
    prompt_per_second: float
    completion_per_second: float
    cache_n: int


@dataclass
class GroupedMetrics:
    """Aggregated metrics grouped by prompt name."""
    prompt_name: str
    n_runs: int
    prompt_tokens_mean: float
    completion_tokens_mean: float
    total_tokens_mean: float
    prompt_ms_mean: float
    completion_ms_mean: float
    total_ms_mean: float
    prompt_per_token_ms_mean: float
    completion_per_token_ms_mean: float
    total_tokens_per_second_mean: float
    completion_tokens_per_second_mean: float
    completion_tokens_per_second_stdev: float
    completion_tokens_per_second_variance: float


def load_raw_data(filepath: str) -> List[Dict]:
    """Load raw timing data from JSONL file."""
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"File not found: {filepath}")
    
    with open(filepath, 'r') as f:
        return [json.loads(line.strip()) for line in f if line.strip()]


def validate_required_fields(record: Dict, record_index: int) -> None:
    """Validate required timing fields are present and non-zero."""
    raw_timings = record.get('raw_timings', {})
    
    required_fields = [
        'prompt_ms', 'prompt_per_token_ms',
        'predicted_ms', 'predicted_per_token_ms',
        'prompt_n', 'predicted_n'
    ]
    
    for field in required_fields:
        if field not in raw_timings:
            raise ValueError(f"Record {record_index}: Missing required field '{field}'")
        
        value = raw_timings[field]
        if isinstance(value, (int, float)) and value <= 0:
            raise ValueError(
                f"Record {record_index}: Field '{field}' must be positive, "
                f"got {value}"
            )


def validate_consistency(record: Dict, record_index: int) -> List[str]:
    """
    Validate consistency between reported throughput, elapsed milliseconds,
    and timed token counts.
    
    Returns list of validation errors (empty if all pass).
    
    Note: llama.cpp may compute per-token metrics differently than
    simple division. We use a 5% tolerance threshold.
    """
    raw_timings = record.get('raw_timings', {})
    errors = []
    
    # Validate prompt timing consistency (5% tolerance)
    prompt_ms = raw_timings.get('prompt_ms', 0)
    prompt_n = raw_timings.get('prompt_n', 0)
    prompt_per_token_ms = raw_timings.get('prompt_per_token_ms', 0)
    
    if prompt_n > 0:
        expected_per_token = prompt_ms / prompt_n
        if prompt_per_token_ms > 0:
            tolerance = 0.05 * expected_per_token
            if abs(expected_per_token - prompt_per_token_ms) > tolerance:
                errors.append(
                    f"Record {record_index}: prompt_ms/prompt_n ({expected_per_token:.6f}) "
                    f"differs from prompt_per_token_ms ({prompt_per_token_ms:.6f}) "
                    f"by {abs(expected_per_token - prompt_per_token_ms)/expected_per_token*100:.1f}%"
                )
    
    # Validate completion timing consistency (5% tolerance)
    completion_ms = raw_timings.get('predicted_ms', 0)
    predicted_n = raw_timings.get('predicted_n', 0)
    completion_per_token_ms = raw_timings.get('predicted_per_token_ms', 0)
    
    if predicted_n > 0:
        expected_completion_per_token = completion_ms / predicted_n
        if completion_per_token_ms > 0:
            tolerance = 0.05 * expected_completion_per_token
            if abs(expected_completion_per_token - completion_per_token_ms) > tolerance:
                errors.append(
                    f"Record {record_index}: predicted_ms/predicted_n ({expected_completion_per_token:.6f}) "
                    f"differs from predicted_per_token_ms ({completion_per_token_ms:.6f}) "
                    f"by {abs(expected_completion_per_token - completion_per_token_ms)/expected_completion_per_token*100:.1f}%"
                )
    
    # Validate throughput consistency (1% tolerance)
    prompt_per_second = raw_timings.get('prompt_per_second', 0)
    completion_per_second = raw_timings.get('predicted_per_second', 0)
    
    if prompt_per_token_ms > 0:
        expected_prompt_per_second = 1000.0 / prompt_per_token_ms
        if prompt_per_second > 0:
            tolerance = 0.01 * expected_prompt_per_second
            if abs(expected_prompt_per_second - prompt_per_second) > tolerance:
                errors.append(
                    f"Record {record_index}: 1000/prompt_per_token_ms ({expected_prompt_per_second:.3f}) "
                    f"differs from prompt_per_second ({prompt_per_second:.3f}) "
                    f"by {abs(expected_prompt_per_second - prompt_per_second)/expected_prompt_per_second*100:.1f}%"
                )
    
    if completion_per_token_ms > 0:
        expected_completion_per_second = 1000.0 / completion_per_token_ms
        if completion_per_second > 0:
            tolerance = 0.01 * expected_completion_per_second
            if abs(expected_completion_per_second - completion_per_second) > tolerance:
                errors.append(
                    f"Record {record_index}: 1000/predicted_per_token_ms ({expected_completion_per_second:.3f}) "
                    f"differs from predicted_per_second ({completion_per_second:.3f}) "
                    f"by {abs(expected_completion_per_second - completion_per_second)/expected_completion_per_second*100:.1f}%"
                )
    
    return errors


def compute_timing_metrics(
    data: List[Dict],
    validate: bool = True,
    check_consistency: bool = True
) -> List[TimingMetrics]:
    """Compute timing metrics from raw data."""
    metrics = []
    
    for idx, record in enumerate(data):
        # Validate required fields
        if validate:
            validate_required_fields(record, idx)
        
        # Check consistency if requested
        if check_consistency:
            consistency_errors = validate_consistency(record, idx)
            if consistency_errors:
                for error in consistency_errors:
                    print(f"WARNING: {error}", file=sys.stderr)
        
        raw_timings = record.get('raw_timings', {})
        
        metrics.append(TimingMetrics(
            run_id=record['run_id'],
            prompt_name=record['prompt_name'],
            prompt_tokens=record['prompt_tokens'],
            completion_tokens=record['completion_tokens'],
            total_tokens=record['total_tokens'],
            prompt_ms=raw_timings['prompt_ms'],
            completion_ms=raw_timings['predicted_ms'],
            prompt_per_token_ms=raw_timings['prompt_per_token_ms'],
            completion_per_token_ms=raw_timings['predicted_per_token_ms'],
            prompt_per_second=raw_timings['prompt_per_second'],
            completion_per_second=raw_timings['predicted_per_second'],
            cache_n=raw_timings.get('cache_n', 0),
        ))
    
    return metrics


def compute_grouped_metrics(metrics: List[TimingMetrics]) -> List[GroupedMetrics]:
    """Compute grouped metrics by prompt name."""
    groups: Dict[str, List[TimingMetrics]] = {}
    for m in metrics:
        if m.prompt_name not in groups:
            groups[m.prompt_name] = []
        groups[m.prompt_name].append(m)
    
    result = []
    for name in sorted(groups.keys()):
        group = groups[name]
        n = len(group)
        
        completion_rates = [m.completion_per_second for m in group]
        completion_rate_mean = mean(completion_rates) if completion_rates else 0
        completion_rate_stdev = stdev(completion_rates) if n > 1 else 0
        completion_rate_variance = variance(completion_rates) if n > 1 else 0
        
        result.append(GroupedMetrics(
            prompt_name=name,
            n_runs=n,
            prompt_tokens_mean=mean([m.prompt_tokens for m in group]),
            completion_tokens_mean=mean([m.completion_tokens for m in group]),
            total_tokens_mean=mean([m.total_tokens for m in group]),
            prompt_ms_mean=mean([m.prompt_ms for m in group]),
            completion_ms_mean=mean([m.completion_ms for m in group]),
            total_ms_mean=mean([m.prompt_ms + m.completion_ms for m in group]),
            prompt_per_token_ms_mean=mean([m.prompt_per_token_ms for m in group]),
            completion_per_token_ms_mean=mean([m.completion_per_token_ms for m in group]),
            total_tokens_per_second_mean=mean([m.total_tokens / ((m.prompt_ms + m.completion_ms) / 1000) 
                                                for m in group if (m.prompt_ms + m.completion_ms) > 0]),
            completion_tokens_per_second_mean=completion_rate_mean,
            completion_tokens_per_second_stdev=completion_rate_stdev,
            completion_tokens_per_second_variance=completion_rate_variance,
        ))
    
    return result


def compute_overall_statistics(metrics: List[TimingMetrics]) -> Dict[str, Any]:
    """Compute overall statistics across all runs."""
    n = len(metrics)
    
    if n == 0:
        return {
            'n_runs': 0,
            'total_prompt_tokens': 0,
            'total_completion_tokens': 0,
            'total_tokens': 0,
            'prompt_throughput': {'mean': 0, 'median': 0, 'stdev': 0, 'variance': 0, 'min': 0, 'max': 0},
            'completion_throughput': {'mean': 0, 'median': 0, 'stdev': 0, 'variance': 0, 'min': 0, 'max': 0},
            'latency': {'mean': 0, 'median': 0, 'stdev': 0, 'variance': 0, 'min': 0, 'max': 0},
            'cache_hits': 0,
            'cache_misses': 0,
        }
    
    prompt_throughputs = [m.prompt_per_second for m in metrics]
    completion_throughputs = [m.completion_per_second for m in metrics]
    total_latencies = [(m.prompt_ms + m.completion_ms) / 1000.0 for m in metrics]
    
    return {
        'n_runs': n,
        'total_prompt_tokens': sum(m.prompt_tokens for m in metrics),
        'total_completion_tokens': sum(m.completion_tokens for m in metrics),
        'total_tokens': sum(m.total_tokens for m in metrics),
        'prompt_throughput': {
            'mean': mean(prompt_throughputs),
            'median': median(prompt_throughputs),
            'stdev': stdev(prompt_throughputs) if n > 1 else 0,
            'variance': variance(prompt_throughputs) if n > 1 else 0,
            'min': min(prompt_throughputs),
            'max': max(prompt_throughputs),
        },
        'completion_throughput': {
            'mean': mean(completion_throughputs),
            'median': median(completion_throughputs),
            'stdev': stdev(completion_throughputs) if n > 1 else 0,
            'variance': variance(completion_throughputs) if n > 1 else 0,
            'min': min(completion_throughputs),
            'max': max(completion_throughputs),
        },
        'latency': {
            'mean': mean(total_latencies),
            'median': median(total_latencies),
            'stdev': stdev(total_latencies) if n > 1 else 0,
            'variance': variance(total_latencies) if n > 1 else 0,
            'min': min(total_latencies),
            'max': max(total_latencies),
        },
        'cache_hits': sum(1 for m in metrics if m.cache_n > 0),
        'cache_misses': sum(1 for m in metrics if m.cache_n == 0),
    }


def main():
    if len(sys.argv) != 2:
        print("Usage: python statistics_computation.py <input.jsonl>", file=sys.stderr)
        sys.exit(1)
    
    filepath = sys.argv[1]
    
    try:
        data = load_raw_data(filepath)
        print(f"Loaded {len(data)} records from {filepath}")
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON: {e}", file=sys.stderr)
        sys.exit(1)
    
    metrics = compute_timing_metrics(data, validate=True, check_consistency=True)
    
    grouped = compute_grouped_metrics(metrics)
    overall = compute_overall_statistics(metrics)
    
    print("\n=== OVERALL STATISTICS ===")
    print(f"N runs: {overall['n_runs']}")
    print(f"Total prompt tokens: {overall['total_prompt_tokens']}")
    print(f"Total completion tokens: {overall['total_completion_tokens']}")
    print(f"Total tokens: {overall['total_tokens']}")
    
    print("\n=== PROMPT THROUGHPUT ===")
    pt = overall['prompt_throughput']
    print(f"Mean: {pt['mean']:.3f} tok/s")
    print(f"Median: {pt['median']:.3f} tok/s")
    print(f"Stdev: {pt['stdev']:.3f} tok/s")
    print(f"Variance: {pt['variance']:.3f}")
    print(f"Min: {pt['min']:.3f} tok/s")
    print(f"Max: {pt['max']:.3f} tok/s")
    
    print("\n=== COMPLETION THROUGHPUT ===")
    ct = overall['completion_throughput']
    print(f"Mean: {ct['mean']:.3f} tok/s")
    print(f"Median: {ct['median']:.3f} tok/s")
    print(f"Stdev: {ct['stdev']:.3f} tok/s")
    print(f"Variance: {ct['variance']:.3f}")
    print(f"Min: {ct['min']:.3f} tok/s")
    print(f"Max: {ct['max']:.3f} tok/s")
    
    print("\n=== LATENCY ===")
    lat = overall['latency']
    print(f"Mean: {lat['mean']:.3f} s")
    print(f"Median: {lat['median']:.3f} s")
    print(f"Stdev: {lat['stdev']:.3f} s")
    print(f"Variance: {lat['variance']:.3f}")
    print(f"Min: {lat['min']:.3f} s")
    print(f"Max: {lat['max']:.3f} s")
    
    print("\n=== CACHE STATISTICS ===")
    print(f"Cache hits: {overall['cache_hits']}")
    print(f"Cache misses: {overall['cache_misses']}")
    
    print("\n=== GROUPED BY PROMPT TYPE ===")
    for g in grouped:
        print(f"\n{g.prompt_name}:")
        print(f"  N runs: {g.n_runs}")
        print(f"  Prompt tokens: {g.prompt_tokens_mean:.1f} (mean), {g.prompt_tokens_mean:.1f} (median)")
        print(f"  Completion tokens: {g.completion_tokens_mean:.1f} (mean), {g.completion_tokens_mean:.1f} (median)")
        print(f"  Generation throughput: {g.completion_tokens_per_second_mean:.3f} tok/s (mean)")
        print(f"  Generation time per token: {g.completion_per_token_ms_mean:.3f} ms (mean)")
        print(f"  Throughput stdev: {g.completion_tokens_per_second_stdev:.3f} tok/s")
        print(f"  Throughput variance: {g.completion_tokens_per_second_variance:.3f}")


if __name__ == "__main__":
    main()
