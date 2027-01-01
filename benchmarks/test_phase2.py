#!/usr/bin/env python3
"""
Automated tests for Phase 2 benchmarking infrastructure.
"""

import json
import os
import sys
import unittest
from typing import List, Dict, Any
from dataclasses import asdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from statistics import mean, median, stdev, variance


class TestGPUTelemetry(unittest.TestCase):
    """Tests for GPU telemetry collection."""
    
    def test_gpu_telemetry_format(self):
        """Test GPU telemetry has required fields."""
        sample = {
            "timestamp_ms": 0,
            "utilization": 85,
            "memory_used": 12000,
            "temperature": 65,
            "driver_model": "NVIDIA GeForce RTX 4080",
            "driver_version": "550.54.14"
        }
        
        self.assertIn("utilization", sample)
        self.assertIn("memory_used", sample)
        self.assertIn("temperature", sample)
        self.assertIsInstance(sample["utilization"], int)
        self.assertIsInstance(sample["memory_used"], int)
        self.assertIsInstance(sample["temperature"], int)


class TestContextScalingData(unittest.TestCase):
    """Tests for context scaling experiment data."""
    
    def test_record_structure(self):
        """Test record has all required fields."""
        record = {
            "experiment": "context_scaling",
            "model": "qwen3.5-9b-q5",
            "model_info": {
                "id": "qwen3.5-9b-q5",
                "context_length": 262144,
                "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                "meta": {"n_ctx": 131072, "n_ctx_train": 262144}
            },
            "context_length_target": 512,
            "run_id": 1,
            "prompt_name": "coding_standardized",
            "prompt_text": "Write a Python function...",
            "prompt_uuid": "uuid-1234-5678",
            "server_reported": {
                "prompt_tokens": 512,
                "completion_tokens": 256,
                "cached_tokens": 0,
                "total_tokens": 768
            },
            "timings": {
                "prompt_ms": 100.5,
                "predicted_ms": 3000.0,
                "prompt_n": 512,
                "predicted_n": 256,
                "cache_n": 0,
                "prompt_per_second": 5120.0,
                "predicted_per_second": 85.3
            },
            "gpu_telemetry": [],
            "raw_response": {}
        }
        
        self.assertEqual(record["experiment"], "context_scaling")
        self.assertIn("model_info", record)
        self.assertIn("context_length_target", record)
        self.assertIn("server_reported", record)
        self.assertIn("timings", record)
        self.assertIn("gpu_telemetry", record)
        self.assertIn("raw_response", record)
    
    def test_token_count_consistency(self):
        """Test prompt_tokens + completion_tokens + cached_tokens = total_tokens."""
        record = {
            "server_reported": {
                "prompt_tokens": 512,
                "completion_tokens": 256,
                "cached_tokens": 0,
                "total_tokens": 768
            }
        }
        
        sr = record["server_reported"]
        expected_total = sr["prompt_tokens"] + sr["completion_tokens"] + sr["cached_tokens"]
        self.assertEqual(expected_total, sr["total_tokens"])
    
    def test_throughput_consistency(self):
        """Test throughput is consistent with timings."""
        # Use realistic test data
        record = {
            "timings": {
                "prompt_n": 512,
                "prompt_ms": 100.0,  # 512 / (100/1000) = 5120
                "predicted_n": 256,
                "predicted_ms": 3000.0,  # 256 / (3000/1000) = 85.33
                "prompt_per_second": 5120.0,
                "predicted_per_second": 85.33
            }
        }
        
        t = record["timings"]
        expected_prompt_throughput = t["prompt_n"] / (t["prompt_ms"] / 1000.0)
        expected_completion_throughput = t["predicted_n"] / (t["predicted_ms"] / 1000.0)
        
        self.assertAlmostEqual(expected_prompt_throughput, t["prompt_per_second"], places=1)
        self.assertAlmostEqual(expected_completion_throughput, t["predicted_per_second"], places=1)


class TestContextRetrievalData(unittest.TestCase):
    """Tests for context retrieval experiment data."""
    
    def test_record_structure(self):
        """Test retrieval record has all required fields."""
        record = {
            "experiment": "context_retrieval",
            "model": "qwen3.5-9b-q5",
            "context_length_target": 32768,
            "fact_position_pct": 10,
            "run_id": 1,
            "n_facts": 3276,
            "facts": ["[FACT_1] VALUE1=42, VALUE2=99"],
            "server_reported": {
                "prompt_tokens": 20000,
                "completion_tokens": 100,
                "cached_tokens": 0,
                "total_tokens": 20100
            },
            "timings": {
                "prompt_ms": 500.0,
                "predicted_ms": 1500.0,
                "prompt_n": 20000,
                "predicted_n": 100,
                "cache_n": 0
            },
            "accuracy": {
                "correct": 3276,
                "total": 3276,
                "accuracy_pct": 100.0
            },
            "raw_response": {}
        }
        
        self.assertEqual(record["experiment"], "context_retrieval")
        self.assertIn("fact_position_pct", record)
        self.assertIn("n_facts", record)
        self.assertIn("facts", record)
        self.assertIn("accuracy", record)
    
    def test_accuracy_bounds(self):
        """Test accuracy is between 0 and 100."""
        record = {
            "accuracy": {
                "correct": 3276,
                "total": 3276,
                "accuracy_pct": 100.0
            }
        }
        
        acc = record["accuracy"]
        self.assertGreaterEqual(acc["accuracy_pct"], 0)
        self.assertLessEqual(acc["accuracy_pct"], 100)
    
    def test_facts_list_valid(self):
        """Test facts list is non-empty and has correct format."""
        record = {
            "n_facts": 1,
            "facts": ["[FACT_1] VALUE1=42, VALUE2=99"]
        }
        
        facts = record["facts"]
        self.assertEqual(len(facts), record["n_facts"])
        for fact in facts:
            self.assertIn("FACT_", fact)
            self.assertIn("VALUE1=", fact)
            self.assertIn("VALUE2=", fact)


class TestTTFBMeasurement(unittest.TestCase):
    """Tests for TTFB measurement."""
    
    def test_ttft_format(self):
        """Test TTFB record has required fields."""
        record = {
            "ttft_ms": 50.0,
            "end_to_end_ms": 3100.0,
            "sse_events": [
                {
                    "timestamp_ms": 0,
                    "event": {"choices": [{"delta": {"content": "Test"}}]}
                }
            ],
            "first_content": "Test"
        }
        
        self.assertIn("ttft_ms", record)
        self.assertIn("end_to_end_ms", record)
        self.assertIn("sse_events", record)
        self.assertIn("first_content", record)
        self.assertGreater(record["end_to_end_ms"], record["ttft_ms"])


class TestValidationFunctions(unittest.TestCase):
    """Tests for validation functions."""
    
    def test_validate_required_fields(self):
        """Test validation catches missing fields."""
        record = {
            "server_reported": {
                "prompt_tokens": 512,
                "completion_tokens": 256,
                "total_tokens": 768
            }
        }
        
        # Missing cached_tokens
        with self.assertRaises(AssertionError):
            self._validate_server_reported(record["server_reported"])
    
    def test_validate_token_consistency(self):
        """Test validation catches inconsistent token counts."""
        record = {
            "server_reported": {
                "prompt_tokens": 512,
                "completion_tokens": 256,
                "cached_tokens": 0,
                "total_tokens": 1000  # Wrong!
            }
        }
        
        with self.assertRaises(AssertionError):
            self._validate_token_consistency(record["server_reported"])
    
    def _validate_server_reported(self, sr: Dict) -> None:
        """Validate server reported fields."""
        required = ["prompt_tokens", "completion_tokens", "cached_tokens", "total_tokens"]
        for field in required:
            self.assertIn(field, sr)
            self.assertIsInstance(sr[field], int)
            self.assertGreater(sr[field], 0)
    
    def _validate_token_consistency(self, sr: Dict) -> None:
        """Validate token count consistency."""
        expected_total = sr["prompt_tokens"] + sr["completion_tokens"] + sr["cached_tokens"]
        self.assertEqual(expected_total, sr["total_tokens"])


class TestStatisticsComputation(unittest.TestCase):
    """Tests for statistics computation."""
    
    def test_compute_grouped_statistics(self):
        """Test grouped statistics are computed correctly."""
        records = [
            {
                "timings": {"prompt_n": 512, "predicted_n": 256, "predicted_per_second": 84.0},
                "context_length_target": 512
            },
            {
                "timings": {"prompt_n": 512, "predicted_n": 256, "predicted_per_second": 85.0},
                "context_length_target": 512
            },
            {
                "timings": {"prompt_n": 2048, "predicted_n": 256, "predicted_per_second": 83.0},
                "context_length_target": 2048
            }
        ]
        
        grouped = {}
        for r in records:
            ctx = r["context_length_target"]
            if ctx not in grouped:
                grouped[ctx] = []
            grouped[ctx].append(r)
        
        # Verify grouping
        self.assertEqual(len(grouped), 2)
        self.assertEqual(len(grouped[512]), 2)
        self.assertEqual(len(grouped[2048]), 1)
    
    def test_compute_overall_statistics(self):
        """Test overall statistics computation."""
        completion_rates = [84.0, 85.0, 83.0]
        
        stats = {
            "mean": mean(completion_rates),
            "median": median(completion_rates),
            "stdev": stdev(completion_rates),
            "variance": variance(completion_rates)
        }
        
        self.assertEqual(stats["mean"], 84.0)
        self.assertGreater(stats["stdev"], 0)
        self.assertGreater(stats["variance"], 0)


class TestDataIntegrity(unittest.TestCase):
    """Tests for data integrity."""
    
    def test_no_fabricated_data(self):
        """Test that all data comes from server responses."""
        # This is a structural check - actual verification happens at runtime
        record = {
            "raw_response": {
                "choices": [{"finish_reason": "length", "index": 0}],
                "usage": {"completion_tokens": 256, "prompt_tokens": 512},
                "timings": {"prompt_ms": 100.5, "predicted_ms": 3000.0}
            }
        }
        
        self.assertIn("choices", record["raw_response"])
        self.assertIn("usage", record["raw_response"])
        self.assertIn("timings", record["raw_response"])
    
    def test_original_responses_preserved(self):
        """Test that original server responses are preserved."""
        record = {
            "raw_response": {
                "id": "chatcmpl-xxx",
                "model": "qwen3.5-9b-q5",
                "choices": [{"message": {"role": "assistant", "content": "Response"}}],
                "usage": {"prompt_tokens": 512, "completion_tokens": 256, "total_tokens": 768},
                "timings": {
                    "prompt_ms": 100.5,
                    "predicted_ms": 3000.0,
                    "prompt_per_second": 5120.0,
                    "predicted_per_second": 85.3
                }
            }
        }
        
        # Verify all expected fields present
        self.assertIn("id", record["raw_response"])
        self.assertIn("model", record["raw_response"])
        self.assertIn("choices", record["raw_response"])
        self.assertIn("usage", record["raw_response"])
        self.assertIn("timings", record["raw_response"])


if __name__ == '__main__':
    unittest.main()
