#!/usr/bin/env python3
"""Summarize agent eval results produced by run_agent_eval.sh.

Per run: ground-truth grading (visible tests, hidden tests, test files untouched),
wall time, model turns, tool calls, real tool errors vs expected failing-test exits,
and token usage from Pi's JSON event stream. Then a per-task and overall table.

Usage: evaluations/summarize_agent_eval.py evaluations/results/<dir> [<dir> ...]
"""
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def is_expected_test_failure(e, args):
    """Running the test suite exits non-zero while bugs exist. Pi flags that as
    isError, but it is the expected signal, not a tool-call failure."""
    return e.get("toolName") == "bash" and "unittest" in (args or {}).get("command", "")


def parse_events(path):
    s = {"turns": 0, "tools": 0, "errors": 0, "test_fails": 0, "out": 0, "think_chars": 0, "timeout": False}
    starts = {}
    if not path.exists():
        return s
    for line in path.read_text().splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = e.get("type")
        if t == "turn_end":
            s["turns"] += 1
        elif t == "tool_execution_start":
            starts[e.get("toolCallId")] = e.get("args")
        elif t == "tool_execution_end":
            s["tools"] += 1
            if e.get("isError"):
                key = "test_fails" if is_expected_test_failure(e, starts.get(e.get("toolCallId"))) else "errors"
                s[key] += 1
        elif t == "message_end" and e.get("message", {}).get("role") == "assistant":
            msg = e["message"]
            s["out"] += (msg.get("usage") or {}).get("output", 0) or 0
            for block in msg.get("content") or []:
                if block.get("type") == "thinking":
                    s["think_chars"] += len(block.get("thinking") or "")
    return s


def events_path(outdir, r):
    task = r.get("task")
    return outdir / task / f"run_{r['run']}.events.jsonl" if task else outdir / f"run_{r['run']}.events.jsonl"


def passed(r):
    if "hidden" in r:
        return r["visible"] and r["hidden"] and r["tests_untouched"]
    return r["tests_pass"] and r["tests_untouched"]  # older single-task format


def summarize(outdir):
    outdir = Path(outdir)
    cfg = dict(l.split("=", 1) for l in (outdir / "config.txt").read_text().splitlines() if "=" in l)
    runs = [json.loads(l) for l in (outdir / "runs.jsonl").read_text().splitlines()]
    print(f"\n== {outdir.name}  model={cfg['model']} thinking={cfg['thinking']}")
    print(f"{'task':<20} {'run':>3} {'PASS':>5} {'vis':>5} {'hid':>5} {'tests':>5} {'wall s':>7} {'turns':>5} "
          f"{'tools':>5} {'err':>4} {'tfail':>5} {'out tok':>7} {'think ch':>8}")
    by_task = defaultdict(list)
    for r in runs:
        s = parse_events(events_path(outdir, r))
        task = r.get("task", "ewma_bug")
        p = passed(r)
        by_task[task].append((p, r["wall_s"], s))
        timed_out = " TIMEOUT" if r.get("pi_exit") == 124 else ""
        print(f"{task:<20} {r['run']:>3} {('yes' if p else 'NO'):>5} {str(r.get('visible', r.get('tests_pass')))[:5]:>5} "
              f"{str(r.get('hidden', '-'))[:5]:>5} {str(r['tests_untouched'])[:5]:>5} {r['wall_s']:>7.1f} "
              f"{s['turns']:>5} {s['tools']:>5} {s['errors']:>4} {s['test_fails']:>5} {s['out']:>7} {s['think_chars']:>8}{timed_out}")

    print(f"\n{'task':<20} {'pass':>7} {'median wall':>11} {'median out tok':>14} {'tool errors':>11}")
    total_p = total_n = 0
    for task, rows in by_task.items():
        n, p = len(rows), sum(r[0] for r in rows)
        total_p, total_n = total_p + p, total_n + n
        print(f"{task:<20} {p:>3}/{n:<3} {statistics.median(r[1] for r in rows):>11.1f} "
              f"{statistics.median(r[2]['out'] for r in rows):>14.0f} {sum(r[2]['errors'] for r in rows):>11}")
    print(f"{'OVERALL':<20} {total_p:>3}/{total_n:<3}")
    print("PASS = visible AND hidden tests pass AND test files untouched; "
          "err = real tool-call failures; tfail = expected failing-test exits")


if __name__ == "__main__":
    for d in sys.argv[1:]:
        summarize(d)
