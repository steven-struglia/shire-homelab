#!/usr/bin/env python3
"""Probe homelab/auto routing through the router at 127.0.0.1:9900.

For each canned prompt (optionally with a tools array attached), send a real
chat completion request with max_tokens=1, then read the router's response
headers to see which role it routed to and why:

  X-Homelab-Routed-Role
  X-Homelab-Route-Reason
  X-Homelab-Backend
  X-Homelab-Upstream-Model

The router also appends the same info to its telemetry log
(~/.local/state/homelab/router-telemetry.jsonl).

Usage:
  python3 scripts/probe_auto_routing.py            # all cases
  python3 scripts/probe_auto_routing.py tools      # filter by case name/tag

Notes:
  - max_tokens=1 keeps generation cheap, but each request still runs full
    prefill, so the probe takes a few seconds per case on the local model.
  - Cases are sent in order; each uses a unique first user message so the
    router's thread-stickiness cache doesn't cross-contaminate results.
  - No dependencies beyond the standard library.
"""

import json
import sys
import urllib.request

ROUTER_URL = "http://127.0.0.1:9900/v1/chat/completions"
AUTO_MODEL = "homelab/auto"

# Minimal Notion-style tool definition, enough to exercise the tools branch.
NOTION_TOOL = {
    "type": "function",
    "function": {
        "name": "notion_search",
        "description": "Search Notion pages and databases.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
        },
    },
}

CASES = [
    # (name, prompt, tools_attached, expected_role, expected_reason)
    ("review", "Please do a code review of this function and fix the bug in the traceback path.", None,
     "homelab/review", "rule:review"),
    ("creative", "Brainstorm 5 Instagram reel hook ideas for my coaching business.", None,
     "homelab/creative", "rule:creative"),
    ("general", "Summarize this CSV report and analyze the quarterly schedule.", None,
     "homelab/general", "rule:general"),
    ("fallback", "What is the capital of Norway?", None,
     "homelab/fast", "rule:default"),
    # The case that matters for orchestration: tools short-circuit everything.
    ("tools_notion", "Brainstorm 5 Instagram reel hook ideas for my coaching business.", [NOTION_TOOL],
     "homelab/general", "tools_present"),
    # Review keywords + tools: still general, tools win over regex rules.
    ("tools_review", "Review this refactor for bugs.", [NOTION_TOOL],
     "homelab/general", "tools_present"),
]


def probe(name: str, prompt: str, tools) -> dict:
    payload = {
        "model": AUTO_MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 1,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
    req = urllib.request.Request(
        ROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        resp.read()  # drain body so the connection closes cleanly
        return {
            "role": resp.headers.get("X-Homelab-Routed-Role"),
            "reason": resp.headers.get("X-Homelab-Route-Reason"),
            "backend": resp.headers.get("X-Homelab-Backend"),
            "upstream": resp.headers.get("X-Homelab-Upstream-Model"),
        }


def main() -> int:
    needle = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    cases = [c for c in CASES if needle in c[0]] if needle else CASES

    failures = 0
    print(f"{'case':<14} {'routed_role':<18} {'reason':<14} {'backend':<16} {'upstream':<14} verdict")
    print("-" * 100)
    for name, prompt, tools, exp_role, exp_reason in cases:
        try:
            got = probe(name, prompt, tools)
        except Exception as e:
            print(f"{name:<14} ERROR: {e}")
            failures += 1
            continue
        ok = got["role"] == exp_role and got["reason"] == exp_reason
        verdict = "OK" if ok else f"MISMATCH (expected {exp_role}/{exp_reason})"
        if not ok:
            failures += 1
        print(f"{name:<14} {got['role']:<18} {got['reason']:<14} {got['backend']:<16} {got['upstream']:<14} {verdict}")

    print()
    if failures:
        print(f"{failures} case(s) did not match expectations — check routes.toml or router.py rules.")
    else:
        print("All cases routed as expected. Telemetry log: ~/.local/state/homelab/router-telemetry.jsonl")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())