#!/usr/bin/env python3
"""Summarize llama-bench JSONL from the raw per-repetition samples.

We recompute stats from samples_ts rather than trusting avg/stddev, because
the mean is sensitive to outliers (e.g. a Windows desktop hiccup) and the
reported stddev_ns has looked inconsistent with the samples.

Usage: benchmarks/summarize_llama_bench.py results/raw/*.jsonl
"""
import json
import statistics
import sys
from pathlib import Path


def label(r):
    if r["n_prompt"] and not r["n_gen"]:
        test = f"pp{r['n_prompt']}"
    elif r["n_gen"] and not r["n_prompt"]:
        test = f"tg{r['n_gen']}"
    else:
        test = f"pp{r['n_prompt']}+tg{r['n_gen']}"
    return test + (f" @ depth {r['n_depth']}" if r.get("n_depth") else "")


def main(paths):
    print(f"{'file':<34} {'test':<22} {'median t/s':>10} {'min':>8} {'max':>8} {'MAD%':>6}  samples")
    for path in paths:
        for line in Path(path).read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            s = r["samples_ts"]
            med = statistics.median(s)
            # Median absolute deviation as a % of the median: robust spread.
            mad = statistics.median(abs(x - med) for x in s) / med * 100
            print(f"{Path(path).name:<34} {label(r):<22} {med:>10.1f} {min(s):>8.1f} {max(s):>8.1f} "
                  f"{mad:>5.2f}%  {[round(x, 1) for x in s]}")


if __name__ == "__main__":
    main(sys.argv[1:])
