#!/usr/bin/env python3
"""Routing accuracy benchmark for homelab/auto (Tier-1 rules vs future classifiers).

Usage:
  ./benchmarks/eval_routing.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "gateway"))

import router  # noqa: E402

CASES = [
    # Coaching / Notion / tools -> homelab/general
    ("notion_tools", {"messages": [{"role": "user", "content": "Check my pages"}], "tools": [{"type": "function"}]}, "homelab/general"),
    ("coaching_checkins", {"messages": [{"role": "user", "content": "Summarize all client check-ins from this week."}]}, "homelab/general"),
    ("coaching_plan", {"messages": [{"role": "user", "content": "Draft next week's coaching plan for Alex."}]}, "homelab/general"),
    ("csv_analysis", {"messages": [{"role": "user", "content": "Analyze this client adherence CSV and flag trends."}]}, "homelab/general"),
    # Marketing / creative -> homelab/creative
    ("ig_hooks", {"messages": [{"role": "user", "content": "Write 5 catchy Instagram Reel hooks for busy parents."}]}, "homelab/creative"),
    ("ig_carousel", {"messages": [{"role": "user", "content": "Turn this myth into a 6-slide carousel with a strong caption."}]}, "homelab/creative"),
    ("content_calendar", {"messages": [{"role": "user", "content": "Build a 2-week content calendar for my fitness marketing."}]}, "homelab/creative"),
    # Code / quant review -> homelab/review
    ("code_review", {"messages": [{"role": "user", "content": "Can you do a code review on this Python function?\n```python\ndef f(x): return x\n```"}]}, "homelab/review"),
    ("quant_leakage", {"messages": [{"role": "user", "content": "Audit this walk-forward backtest for look-ahead leakage and Sharpe bias."}]}, "homelab/review"),
    ("traceback", {"messages": [{"role": "user", "content": "Here is the stack trace from my server crash, what's the bug?"}]}, "homelab/review"),
    # Fast / simple Q&A -> homelab/fast
    ("quick_fact", {"messages": [{"role": "user", "content": "What time is it in Tokyo right now?"}]}, "homelab/fast"),
    ("quick_math", {"messages": [{"role": "user", "content": "Convert 185 pounds to kilograms."}]}, "homelab/fast"),
]


def main() -> int:
    cfg = router.load_config(router.DEFAULT_CONFIG)
    passed = 0
    for cid, payload, expected in CASES:
        router._THREAD_CACHE.clear()
        got, reason = router.classify_auto_role(cfg, payload)
        ok = got == expected
        passed += int(ok)
        mark = "PASS" if ok else "FAIL"
        print(f"[{mark}] {cid:20s} expected={expected:16s} got={got:16s} ({reason})")
    print(f"\nRouting accuracy: {passed}/{len(CASES)}")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
