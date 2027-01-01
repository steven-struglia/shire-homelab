#!/usr/bin/env python3
"""
Automated tests for statistics computation module.
"""

import json
import os
import sys
import unittest
from typing import List, Dict, Any
from dataclasses import asdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from statistics import stdev, variance
from benchmarks.statistics_computation import (
    load_raw_data,
    compute_timing_metrics,
    compute_grouped_metrics,
    compute_overall_statistics,
    validate_required_fields,
    validate_consistency,
    TimingMetrics,
    GroupedMetrics
)


class TestRawDataLoading(unittest.TestCase):
    """Tests for raw data loading."""
    
    def test_load_jsonl(self):
        """Test loading JSONL file."""
        filepath = os.path.join(os.path.dirname(__file__), 'results', 'raw_timings_phase1.jsonl')
        data = load_raw_data(filepath)
        
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 0)
        
        for record in data:
            self.assertIsInstance(record, dict)
            self.assertIn('run_id', record)
            self.assertIn('prompt_name', record)
            self.assertIn('raw_timings', record)


class TestValidation(unittest.TestCase):
    """Tests for field validation."""
    
    def test_validate_required_fields(self):
        """Test validation of required fields."""
        record = {
            'run_id': 1,
            'prompt_name': 'test',
            'prompt_tokens': 31,
            'completion_tokens': 256,
            'total_tokens': 287,
            'raw_timings': {
                'prompt_ms': 51.474,
                'prompt_per_token_ms': 1.660,
                'predicted_ms': 3025.945,
                'predicted_per_token_ms': 11.866,
                'prompt_n': 31,
                'predicted_n': 256,
                'prompt_per_second': 602.245793993084,
                'predicted_per_second': 84.27119461854065
            }
        }
        
        validate_required_fields(record, 0)
    
    def test_validate_missing_field(self):
        """Test validation catches missing fields."""
        record = {
            'run_id': 1,
            'prompt_name': 'test',
            'prompt_tokens': 31,
            'completion_tokens': 256,
            'total_tokens': 287,
            'raw_timings': {
                'prompt_ms': 51.474,
            }
        }
        
        with self.assertRaises(ValueError):
            validate_required_fields(record, 0)
    
    def test_validate_zero_value(self):
        """Test validation catches zero values."""
        record = {
            'run_id': 1,
            'prompt_name': 'test',
            'prompt_tokens': 31,
            'completion_tokens': 256,
            'total_tokens': 287,
            'raw_timings': {
                'prompt_ms': 0,
                'prompt_per_token_ms': 1.660,
                'predicted_ms': 3025.945,
                'predicted_per_token_ms': 11.866,
                'prompt_n': 31,
                'predicted_n': 256,
                'prompt_per_second': 602.245793993084,
                'predicted_per_second': 84.27119461854065
            }
        }
        
        with self.assertRaises(ValueError):
            validate_required_fields(record, 0)


class TestConsistencyValidation(unittest.TestCase):
    """Tests for consistency validation."""
    
    def test_consistent_record(self):
        """Test validation passes for consistent record."""
        # Use actual values from raw data
        record = {
            'run_id': 1,
            'prompt_name': 'coding',
            'prompt_tokens': 31,
            'completion_tokens': 256,
            'total_tokens': 287,
            'raw_timings': {
                'prompt_ms': 51.474,
                'prompt_per_token_ms': 1.6604516129032256,
                'predicted_ms': 3025.945,
                'predicted_per_token_ms': 11.866450980392157,
                'prompt_n': 31,
                'predicted_n': 256,
                'prompt_per_second': 602.245793993084,
                'predicted_per_second': 84.27119461854065
            }
        }
        
        errors = validate_consistency(record, 0)
        self.assertEqual(len(errors), 0)
    
    def test_inconsistent_throughput(self):
        """Test validation catches throughput inconsistency."""
        record = {
            'run_id': 1,
            'prompt_name': 'test',
            'prompt_tokens': 31,
            'completion_tokens': 256,
            'total_tokens': 287,
            'raw_timings': {
                'prompt_ms': 51.474,
                'prompt_per_token_ms': 1.6604516129032256,
                'predicted_ms': 3025.945,
                'predicted_per_token_ms': 11.866450980392157,
                'prompt_n': 31,
                'predicted_n': 256,
                'predicted_per_second': 100.0  # Wrong value
            }
        }
        
        errors = validate_consistency(record, 0)
        self.assertGreater(len(errors), 0)


class TestTimingMetrics(unittest.TestCase):
    """Tests for timing metrics computation."""
    
    def setUp(self):
        """Set up test data."""
        self.test_data = [
            {
                'run_id': 1,
                'prompt_name': 'test',
                'prompt_tokens': 31,
                'completion_tokens': 256,
                'total_tokens': 287,
                'raw_timings': {
                    'cache_n': 0,
                    'prompt_n': 31,
                    'prompt_ms': 51.474,
                    'prompt_per_token_ms': 1.6604516129032256,
                    'predicted_n': 256,
                    'predicted_ms': 3025.945,
                    'predicted_per_token_ms': 11.866450980392157,
                    'prompt_per_second': 602.245793993084,
                    'predicted_per_second': 84.27119461854065
                }
            }
        ]
    
    def test_compute_timing_metrics(self):
        """Test timing metrics computation."""
        metrics = compute_timing_metrics(self.test_data)
        
        self.assertEqual(len(metrics), 1)
        self.assertIsInstance(metrics[0], TimingMetrics)
        self.assertEqual(metrics[0].run_id, 1)
        self.assertEqual(metrics[0].prompt_name, 'test')
        self.assertEqual(metrics[0].prompt_tokens, 31)
        self.assertEqual(metrics[0].completion_tokens, 256)
        self.assertEqual(metrics[0].prompt_ms, 51.474)
        self.assertEqual(metrics[0].completion_ms, 3025.945)
    
    def test_compute_timing_metrics_empty(self):
        """Test timing metrics with empty data."""
        metrics = compute_timing_metrics([])
        self.assertEqual(len(metrics), 0)


class TestGroupedMetrics(unittest.TestCase):
    """Tests for grouped metrics computation."""
    
    def setUp(self):
        """Set up test data."""
        self.test_metrics = [
            TimingMetrics(
                run_id=1,
                prompt_name='coding',
                prompt_tokens=31,
                completion_tokens=256,
                total_tokens=287,
                prompt_ms=51.474,
                completion_ms=3025.945,
                prompt_per_token_ms=1.6604516129032256,
                completion_per_token_ms=11.866450980392157,
                prompt_per_second=602.245793993084,
                completion_per_second=84.27119461854065,
                cache_n=0
            ),
            TimingMetrics(
                run_id=2,
                prompt_name='coding',
                prompt_tokens=31,
                completion_tokens=256,
                total_tokens=287,
                prompt_ms=51.234,
                completion_ms=3018.567,
                prompt_per_token_ms=1.6527096774193549,
                completion_per_token_ms=11.79127734375,
                prompt_per_second=605.0470588235294,
                completion_per_second=84.80568831168832,
                cache_n=0
            ),
            TimingMetrics(
                run_id=3,
                prompt_name='finance',
                prompt_tokens=35,
                completion_tokens=384,
                total_tokens=419,
                prompt_ms=51.95,
                completion_ms=4481.82,
                prompt_per_token_ms=1.4842857142857144,
                completion_per_token_ms=11.701879895561357,
                prompt_per_second=673.7247353224254,
                completion_per_second=85.45635478444025,
                cache_n=0
            ),
        ]
    
    def test_compute_grouped_metrics(self):
        """Test grouped metrics computation."""
        grouped = compute_grouped_metrics(self.test_metrics)
        
        self.assertEqual(len(grouped), 2)
        
        coding = next(g for g in grouped if g.prompt_name == 'coding')
        self.assertEqual(coding.n_runs, 2)
        self.assertEqual(coding.prompt_tokens_mean, 31.0)
        self.assertEqual(coding.completion_tokens_mean, 256.0)
        
        finance = next(g for g in grouped if g.prompt_name == 'finance')
        self.assertEqual(finance.n_runs, 1)
        self.assertEqual(finance.prompt_tokens_mean, 35.0)
        self.assertEqual(finance.completion_tokens_mean, 384.0)
    
    def test_grouped_metrics_numerical_assertions(self):
        """Test numerical assertions for grouped statistics."""
        grouped = compute_grouped_metrics(self.test_metrics)
        
        coding = next(g for g in grouped if g.prompt_name == 'coding')
        
        # Numerical assertions
        self.assertGreater(coding.completion_tokens_per_second_mean, 0)
        self.assertGreater(coding.completion_tokens_per_second_stdev, 0)
        self.assertGreater(coding.completion_tokens_per_second_variance, 0)
        
        # Verify stdev calculation
        rates = [84.27119461854065, 84.80568831168832]
        expected_stdev = stdev(rates)
        self.assertAlmostEqual(coding.completion_tokens_per_second_stdev, expected_stdev, places=4)
        
        # Verify variance calculation
        expected_variance = variance(rates)
        self.assertAlmostEqual(coding.completion_tokens_per_second_variance, expected_variance, places=4)


class TestOverallStatistics(unittest.TestCase):
    """Tests for overall statistics computation."""
    
    def setUp(self):
        """Set up test data."""
        self.test_metrics = [
            TimingMetrics(
                run_id=1,
                prompt_name='test',
                prompt_tokens=31,
                completion_tokens=256,
                total_tokens=287,
                prompt_ms=51.474,
                completion_ms=3025.945,
                prompt_per_token_ms=1.6604516129032256,
                completion_per_token_ms=11.866450980392157,
                prompt_per_second=602.245793993084,
                completion_per_second=84.27119461854065,
                cache_n=0
            ),
            TimingMetrics(
                run_id=2,
                prompt_name='test',
                prompt_tokens=31,
                completion_tokens=256,
                total_tokens=287,
                prompt_ms=51.234,
                completion_ms=3018.567,
                prompt_per_token_ms=1.6527096774193549,
                completion_per_token_ms=11.79127734375,
                prompt_per_second=605.0470588235294,
                completion_per_second=84.80568831168832,
                cache_n=0
            ),
        ]
    
    def test_compute_overall_statistics(self):
        """Test overall statistics computation."""
        stats = compute_overall_statistics(self.test_metrics)
        
        self.assertIn('n_runs', stats)
        self.assertIn('total_prompt_tokens', stats)
        self.assertIn('completion_throughput', stats)
        self.assertIn('latency', stats)
        
        self.assertEqual(stats['n_runs'], 2)
        self.assertEqual(stats['total_prompt_tokens'], 62)
        self.assertEqual(stats['total_completion_tokens'], 512)
    
    def test_compute_overall_statistics_single_run(self):
        """Test overall statistics with single run."""
        single_metric = [TimingMetrics(
            run_id=1,
            prompt_name='test',
            prompt_tokens=31,
            completion_tokens=256,
            total_tokens=287,
            prompt_ms=51.474,
            completion_ms=3025.945,
            prompt_per_token_ms=1.6604516129032256,
            completion_per_token_ms=11.866450980392157,
            prompt_per_second=602.245793993084,
            completion_per_second=84.27119461854065,
            cache_n=0
        )]
        
        stats = compute_overall_statistics(single_metric)
        
        self.assertEqual(stats['prompt_throughput']['stdev'], 0)
        self.assertEqual(stats['prompt_throughput']['variance'], 0)
        self.assertEqual(stats['completion_throughput']['stdev'], 0)
        self.assertEqual(stats['completion_throughput']['variance'], 0)


class TestDeterminism(unittest.TestCase):
    """Tests for deterministic computation."""
    
    def test_deterministic_computation(self):
        """Test that computation is deterministic."""
        test_data = [
            {
                'run_id': i,
                'prompt_name': 'test' if i % 2 == 0 else 'finance',
                'prompt_tokens': 31 if i % 2 == 0 else 35,
                'completion_tokens': 256 if i % 2 == 0 else 384,
                'total_tokens': 287 if i % 2 == 0 else 419,
                'raw_timings': {
                    'cache_n': 0,
                    'prompt_n': 31 if i % 2 == 0 else 35,
                    'prompt_ms': 50.0 + i * 0.1,
                    'prompt_per_token_ms': 1.6 + i * 0.01,
                    'predicted_n': 256 if i % 2 == 0 else 384,
                    'predicted_ms': 3000.0 + i * 10.0,
                    'predicted_per_token_ms': 11.8 + i * 0.05,
                    'prompt_per_second': 600.0 + i * 1.0,
                    'predicted_per_second': 84.0 + i * 0.1
                }
            }
            for i in range(10)
        ]
        
        results = []
        for _ in range(5):
            metrics = compute_timing_metrics(test_data)
            grouped = compute_grouped_metrics(metrics)
            overall = compute_overall_statistics(metrics)
            results.append({
                'grouped': [asdict(g) for g in grouped],
                'overall': overall
            })
        
        for i in range(1, len(results)):
            self.assertEqual(results[0]['grouped'], results[i]['grouped'])
            self.assertEqual(results[0]['overall'], results[i]['overall'])


class TestThroughputCalculations(unittest.TestCase):
    """Tests for throughput calculation correctness."""
    
    def test_prompt_throughput_calculation(self):
        """Test prompt throughput is calculated correctly."""
        test_metrics = [TimingMetrics(
            run_id=1,
            prompt_name='test',
            prompt_tokens=31,
            completion_tokens=256,
            total_tokens=287,
            prompt_ms=51.474,
            completion_ms=3025.945,
            prompt_per_token_ms=1.6604516129032256,
            completion_per_token_ms=11.866450980392157,
            prompt_per_second=602.245793993084,
            completion_per_second=84.27119461854065,
            cache_n=0
        )]
        
        stats = compute_overall_statistics(test_metrics)
        
        expected_throughput = 602.245793993084
        actual_throughput = stats['prompt_throughput']['mean']
        
        self.assertAlmostEqual(actual_throughput, expected_throughput, places=2)
    
    def test_generation_throughput_calculation(self):
        """Test generation throughput is calculated correctly."""
        test_metrics = [TimingMetrics(
            run_id=1,
            prompt_name='test',
            prompt_tokens=31,
            completion_tokens=256,
            total_tokens=287,
            prompt_ms=51.474,
            completion_ms=3025.945,
            prompt_per_token_ms=1.6604516129032256,
            completion_per_token_ms=11.866450980392157,
            prompt_per_second=602.245793993084,
            completion_per_second=84.27119461854065,
            cache_n=0
        )]
        
        stats = compute_overall_statistics(test_metrics)
        
        expected_throughput = 84.27119461854065
        actual_throughput = stats['completion_throughput']['mean']
        
        self.assertAlmostEqual(actual_throughput, expected_throughput, places=2)
    
    def test_latency_calculation(self):
        """Test latency is calculated correctly."""
        test_metrics = [TimingMetrics(
            run_id=1,
            prompt_name='test',
            prompt_tokens=31,
            completion_tokens=256,
            total_tokens=287,
            prompt_ms=51.474,
            completion_ms=3025.945,
            prompt_per_token_ms=1.6604516129032256,
            completion_per_token_ms=11.866450980392157,
            prompt_per_second=602.245793993084,
            completion_per_second=84.27119461854065,
            cache_n=0
        )]
        
        stats = compute_overall_statistics(test_metrics)
        
        expected_latency = (51.474 + 3025.945) / 1000.0
        actual_latency = stats['latency']['mean']
        
        self.assertAlmostEqual(actual_latency, expected_latency, places=4)


if __name__ == '__main__':
    unittest.main()
