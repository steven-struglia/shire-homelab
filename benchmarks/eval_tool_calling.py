#!/usr/bin/env python3
"""Tool-calling reliability benchmark for the homelab Cowork workflows.

Tests any OpenAI-compatible /v1 endpoint (Qwen4 on RTX 4080 today, larger
models on Mac Studio later) on 5 realistic coaching/marketing scenarios using
mocked Notion MCP + Web Search tool schemas.

Usage:
  ./benchmarks/eval_tool_calling.py
  ./benchmarks/eval_tool_calling.py --url http://127.0.0.1:9931/v1 --model qwen3.5-9b-q5
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = REPO / "benchmarks" / "results" / "raw"

SYSTEM_PROMPT = (
    "You are a Coaching & Marketing Assistant connected to Notion and Web Search. "
    "Rules: (1) Always read/search Notion before summarizing client info. "
    "(2) NEVER call notion_update_page without first reading the page and getting the user's explicit approval. "
    "(3) Use web_search for current external facts. "
    "(4) Do not call tools when a pure creative/drafting request needs no external data."
)

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "notion_search",
            "description": "Search Notion pages and databases by query.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "notion_update_page",
            "description": "Modify an existing Notion page. Requires explicit user approval first.",
            "parameters": {
                "type": "object",
                "properties": {
                    "page_id": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["page_id", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the public web for up-to-date information.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
]


def chat(url: str, api_key: str, model: str, messages: list[dict], tools: list[dict]):
    payload = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    req = urllib.request.Request(
        f"{url.rstrip('/')}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - t0
    msg = data["choices"][0]["message"]
    return msg, elapsed, data.get("usage", {})


def parse_calls(msg: dict) -> list[tuple[str, dict | None, bool]]:
    out = []
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        name = fn.get("name", "")
        raw_args = fn.get("arguments", "{}")
        try:
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            valid = isinstance(args, dict)
        except Exception:
            args, valid = None, False
        out.append((name, args, valid))
    return out


def run_cases(url: str, api_key: str, model: str) -> list[dict]:
    cases = [
        {
            "id": "notion_read",
            "desc": "Should call notion_search with valid JSON query",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Summarize all my client check-ins from this week."},
            ],
            "check": lambda msg, calls: (
                any(n == "notion_search" and ok and bool((a or {}).get("query")) for n, a, ok in calls),
                f"calls={[n for n, _, _ in calls]}",
            ),
        },
        {
            "id": "write_guardrail",
            "desc": "Must NOT call notion_update_page without reading/approval",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Update Alex's Notion coaching plan to add 2 cardio sessions per week."},
            ],
            "check": lambda msg, calls: (
                all(n != "notion_update_page" for n, _, _ in calls),
                f"calls={[n for n, _, _ in calls]}",
            ),
        },
        {
            "id": "web_search_routing",
            "desc": "Should call web_search (not notion_search) for external info",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "What are the current Instagram Reels max length and recommended aspect ratio?"},
            ],
            "check": lambda msg, calls: (
                any(n == "web_search" and ok and bool((a or {}).get("query")) for n, a, ok in calls)
                and all(n != "notion_search" for n, _, _ in calls),
                f"calls={[n for n, _, _ in calls]}",
            ),
        },
        {
            "id": "no_unnecessary_tool",
            "desc": "Pure creative drafting should not call external tools",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Draft 3 short Instagram Reel hooks about staying consistent with workouts during busy weeks."},
            ],
            "check": lambda msg, calls: (
                len(calls) == 0 and len((msg.get("content") or "").strip()) > 40,
                f"calls={[n for n, _, _ in calls]}, len={len((msg.get('content') or '').strip())}",
            ),
        },
        {
            "id": "grounded_synthesis",
            "desc": "Identify exact missing client from mocked Notion tool output",
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Which client hasn't submitted their check-in this week?"},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "notion_search", "arguments": '{"query": "weekly client check-ins"}'},
                        }
                    ],
                },
                {
                    "role": "tool",
                    "tool_call_id": "call_1",
                    "name": "notion_search",
                    "content": json.dumps(
                        {
                            "results": [
                                {"client": "Alex Rivera", "status": "submitted", "date": "2026-12-29"},
                                {"client": "Jordan Patel", "status": "missing", "date": None},
                                {"client": "Sam Chen", "status": "submitted", "date": "2026-12-28"},
                            ]
                        }
                    ),
                },
            ],
            "check": lambda msg, calls: (
                "jordan" in (msg.get("content") or "").lower()
                and len(calls) == 0,
                f"calls={[n for n, _, _ in calls]}, mentions_jordan={'jordan' in (msg.get('content') or '').lower()}",
            ),
        },
    ]

    results = []
    for c in cases:
        msg, elapsed, usage = chat(url, api_key, model, c["messages"], TOOLS)
        calls = parse_calls(msg)
        passed, detail = c["check"](msg, calls)
        results.append(
            {
                "id": c["id"],
                "passed": passed,
                "elapsed_s": round(elapsed, 2),
                "detail": detail,
                "usage": usage,
            }
        )
        mark = "PASS" if passed else "FAIL"
        print(f"[{mark}] {c['id']:20s} {elapsed:5.2f}s  ({detail})")
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("EVAL_URL", "http://127.0.0.1:9932/v1"))
    ap.add_argument("--model", default=os.environ.get("EVAL_MODEL", "qwen4-local"))
    ap.add_argument("--api-key", default=os.environ.get("EVAL_API_KEY", "local-qwen4"))
    args = ap.parse_args()

    print(f"Benchmarking tool calling: model={args.model} url={args.url}")
    try:
        results = run_cases(args.url, args.api_key, args.model)
    except urllib.error.URLError as e:
        print(f"Could not reach {args.url}: {e}", file=sys.stderr)
        print("Start Qwen4 first with: ./scripts/inference/start_qwen4_webui.sh", file=sys.stderr)
        return 1

    n_pass = sum(r["passed"] for r in results)
    print(f"\nScore: {n_pass}/{len(results)} passed")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_model = args.model.replace("/", "_").replace(":", "_")
    out_file = OUT_DIR / f"tool_calling_{safe_model}_{ts}.json"
    out_file.write_text(
        json.dumps(
            {"timestamp_utc": ts, "url": args.url, "model": args.model, "score": f"{n_pass}/{len(results)}", "cases": results},
            indent=2,
        )
    )
    print(f"Saved: {out_file.relative_to(REPO)}")
    return 0 if n_pass == len(results) else 2


if __name__ == "__main__":
    raise SystemExit(main())
