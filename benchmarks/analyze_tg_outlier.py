#!/usr/bin/env python3
"""Align llama-bench repetitions with nvidia-smi telemetry.

llama-bench gives per-repetition durations but no timestamps. Repetitions run
back-to-back right before the process exits, so we place them by walking
backwards from the recorded end time. Alignment error is roughly the model
teardown time (~0.1-0.3 s), small relative to ~1.2 s repetitions.

Usage: benchmarks/analyze_tg_outlier.py benchmarks/results/raw/outlier_<stamp>
"""
import csv
import json
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

TS_FMT = "%Y/%m/%d %H:%M:%S.%f"


def parse_ts(s):
    s = s.strip()
    date, time = s.split(" ")
    hms, frac = time.split(".")
    return datetime.strptime(f"{date} {hms}.{frac[:6]}", TS_FMT)


def load_gpu(path):
    rows = []
    for r in csv.reader(path.read_text().splitlines()):
        if len(r) < 8:
            continue
        rows.append({
            "t": parse_ts(r[0]), "pstate": r[1].strip(), "sm": float(r[2]), "mem": float(r[3]),
            "w": float(r[4]), "util": float(r[5]), "temp": float(r[6]), "reasons": r[7].strip(),
        })
    return rows


def analyze(outdir, label):
    rec = json.loads((outdir / f"{label}.jsonl").read_text().splitlines()[0])
    durations = [ns / 1e9 for ns in rec["samples_ns"]]
    end = parse_ts((outdir / f"{label}.end").read_text())
    gpu = load_gpu(outdir / f"{label}.gpu.csv")

    # Walk backwards from the end to place each repetition.
    windows, t = [], end
    for d in reversed(durations):
        windows.append((t - timedelta(seconds=d), t))
        t -= timedelta(seconds=d)
    windows.reverse()

    med = statistics.median(rec["samples_ts"])
    print(f"\n== {label}: median {med:.1f} t/s")
    print(f"{'rep':>3} {'t/s':>7} {'dur s':>6} {'start':>12} {'SM MHz':>7} {'mem MHz':>8} {'W':>6} {'util%':>6} {'pstate':>6}  reasons")
    for i, ((a, b), ts) in enumerate(zip(windows, rec["samples_ts"]), 1):
        w = [g for g in gpu if a <= g["t"] <= b]
        if w:
            sm = statistics.mean(g["sm"] for g in w)
            mem = statistics.mean(g["mem"] for g in w)
            watts = statistics.mean(g["w"] for g in w)
            util = statistics.mean(g["util"] for g in w)
            ps = ",".join(sorted({g["pstate"] for g in w}))
            reasons = ",".join(sorted({g["reasons"] for g in w}))
        else:
            sm = mem = watts = util = float("nan"); ps = reasons = "-"
        flag = "  <-- SLOW" if ts < 0.7 * med else ""
        print(f"{i:>3} {ts:>7.1f} {(b - a).total_seconds():>6.2f} {a.strftime('%H:%M:%S.%f')[:-4]:>12} "
              f"{sm:>7.0f} {mem:>8.0f} {watts:>6.1f} {util:>6.0f} {ps:>6}  {reasons}{flag}")


def main(outdir):
    outdir = Path(outdir)
    for label in ("graphs_on", "graphs_off"):
        if (outdir / f"{label}.jsonl").exists():
            analyze(outdir, label)
    print("\nReading: a slow rep with normal clocks/power/util points at the software side (H2);"
          "\nlow util or a clock/pstate drop during the slow rep points at the GPU/driver/OS (H1).")


if __name__ == "__main__":
    main(sys.argv[1])
