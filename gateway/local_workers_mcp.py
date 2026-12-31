#!/usr/bin/env python3
"""Zero-dependency Streamable HTTP MCP server exposing local homelab models as subagents.

Allows frontier orchestrators (Antigravity Gemini Neon / Claude Opus in Open WebUI
or `agy` CLI) to delegate bounded subtasks to local models via `homelab-router`
(http://127.0.0.1:9900/v1), preserving frontier quota and keeping sensitive
context local.

Tools exposed via MCP (POST /mcp):
  - list_local_roles  : list available homelab/* roles and live backend health
  - delegate_local    : run a single bounded task on a local role
  - parallel_local    : fan out multiple independent subtasks concurrently

Usage:
  ./gateway/local_workers_mcp.py
  ./gateway/local_workers_mcp.py --port 9901 --router-url http://127.0.0.1:9900
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from local_executor import execute_in_worktree

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "homelab-workers", "version": "0.1.0"}

TOOLS = [
    {
        "name": "list_local_roles",
        "description": "List available local homelab model roles (homelab/general, homelab/creative, homelab/review, homelab/fast, homelab/auto) and live backend health.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "delegate_local",
        "description": "Delegate a bounded subtask to a local homelab model role via homelab-router. Use this to offload summarization, drafting, log analysis, boilerplate code, or independent review to free local hardware.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "role": {
                    "type": "string",
                    "description": "Target role ID (e.g. 'homelab/general', 'homelab/creative', 'homelab/review', 'homelab/fast', 'homelab/auto').",
                    "default": "homelab/general",
                },
                "task": {
                    "type": "string",
                    "description": "Clear, self-contained instruction for the local worker model.",
                },
                "context": {
                    "type": "string",
                    "description": "Optional text, code snippet, log excerpt, or notes for the local worker to process.",
                    "default": "",
                },
                "system_prompt": {
                    "type": "string",
                    "description": "Optional system prompt override for the worker.",
                    "default": "You are a concise, accurate local worker subagent. Return only the requested output with no filler.",
                },
                "max_tokens": {
                    "type": "integer",
                    "description": "Max output tokens for the worker response (default 2048).",
                    "default": 2048,
                },
            },
            "required": ["task"],
        },
    },
    {
        "name": "parallel_local",
        "description": "Run multiple independent bounded subtasks across local homelab model roles in parallel and return all results.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tasks": {
                    "type": "array",
                    "description": "List of subtask objects, each with {role, task, context?, max_tokens?}.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "role": {"type": "string", "default": "homelab/general"},
                            "task": {"type": "string"},
                            "context": {"type": "string", "default": ""},
                            "max_tokens": {"type": "integer", "default": 1024},
                        },
                        "required": ["task"],
                    },
                }
            },
            "required": ["tasks"],
        },
    },
    {
        "name": "execute_local_in_worktree",
        "description": "Level B autonomous local execution: run a bounded read/edit/test agent loop on a local homelab model inside an isolated git worktree, returning only the final git diff, verification result, and token/TPS metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Path to a git repo inside ~/projects (e.g. '/home/lab/projects/homelab')."},
                "task": {"type": "string", "description": "Clear coding task spec for the local agent."},
                "verify_command": {"type": "string", "description": "Deterministic test/lint command that must exit 0.", "default": ""},
                "role": {"type": "string", "default": "homelab/general"},
                "task_name": {"type": "string", "default": "exec"},
                "max_steps": {"type": "integer", "default": 8},
                "timeout_s": {"type": "number", "default": 120.0},
                "keep_worktree": {"type": "boolean", "default": False},
            },
            "required": ["repo_path", "task"],
        },
    },
]


def http_json(url: str, payload: dict | None = None, timeout: float = 180.0) -> tuple[int, dict, dict]:
    headers = {"Accept": "application/json", "Authorization": "Bearer homelab-workers-mcp"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, (json.loads(raw) if raw else {}), dict(resp.headers.items())


def call_local_worker(router_base: str, args: dict) -> dict:
    role = args.get("role") or "homelab/general"
    task = args.get("task") or ""
    context = args.get("context") or ""
    sys_prompt = args.get("system_prompt") or (
        "You are a concise, accurate local worker subagent. Return only the requested output with no filler."
    )
    max_tokens = int(args.get("max_tokens") or 2048)
    enable_thinking = bool(args.get("enable_thinking", False))

    user_msg = f"{task}\n\nContext:\n{context}" if context else task
    payload = {
        "model": role,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_msg},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.3,
        "chat_template_kwargs": {"enable_thinking": enable_thinking},
    }
    t0 = time.perf_counter()
    _, data, hdrs = http_json(f"{router_base.rstrip('/')}/v1/chat/completions", payload=payload, timeout=180.0)
    elapsed = round(time.perf_counter() - t0, 2)
    msg = (data.get("choices") or [{}])[0].get("message") or {}
    content = (msg.get("content") or msg.get("reasoning_content") or "").strip()
    return {
        "role": hdrs.get("X-Homelab-Routed-Role", role),
        "backend": hdrs.get("X-Homelab-Backend", "unknown"),
        "upstream_model": hdrs.get("X-Homelab-Upstream-Model", data.get("model", "unknown")),
        "elapsed_s": elapsed,
        "usage": data.get("usage", {}),
        "output": content,
    }


def execute_tool(router_base: str, name: str, arguments: dict) -> dict:
    if name == "list_local_roles":
        _, health, _ = http_json(f"{router_base.rstrip('/')}/health", timeout=5.0)
        _, models, _ = http_json(f"{router_base.rstrip('/')}/v1/models", timeout=5.0)
        return {"health": health, "roles": models.get("data", [])}

    if name == "delegate_local":
        return call_local_worker(router_base, arguments)

    if name == "parallel_local":
        subtasks = arguments.get("tasks") or []
        if not isinstance(subtasks, list) or not subtasks:
            raise ValueError("'tasks' must be a non-empty list")
        max_workers = min(4, len(subtasks))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            results = list(pool.map(lambda t: call_local_worker(router_base, t), subtasks))
        return {"count": len(results), "results": results}

    if name == "execute_local_in_worktree":
        return execute_in_worktree(
            router_base,
            repo_path=arguments["repo_path"],
            task=arguments["task"],
            verify_command=arguments.get("verify_command", ""),
            role=arguments.get("role") or "homelab/general",
            task_name=arguments.get("task_name") or "exec",
            max_steps=int(arguments.get("max_steps") or 8),
            timeout_s=float(arguments.get("timeout_s") or 120.0),
            keep_worktree=bool(arguments.get("keep_worktree", False)),
        )

    raise ValueError(f"Unknown tool: {name}")


def make_handler(router_base: str):
    class McpHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args):
            sys.stderr.write(f"[workers-mcp] {self.address_string()} - {fmt % args}\n")

        def send_json(self, code: int, obj: dict):
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/health":
                self.send_json(200, {"status": "ok", "router_url": router_base, "tools": [t["name"] for t in TOOLS]})
                return
            self.send_json(405, {"error": "Use POST /mcp for JSON-RPC requests"})

        def do_POST(self):
            if self.path not in ("/mcp", "/"):
                self.send_json(404, {"error": f"Unknown path: {self.path}"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                req = json.loads(raw.decode("utf-8"))
            except Exception as e:
                self.send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}})
                return

            req_id = req.get("id")
            method = req.get("method", "")
            params = req.get("params") or {}

            # Notifications (no id) -> 202 Accepted
            if req_id is None and method.startswith("notifications/"):
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if method == "initialize":
                self.send_json(
                    200,
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "protocolVersion": PROTOCOL_VERSION,
                            "capabilities": {"tools": {}},
                            "serverInfo": SERVER_INFO,
                        },
                    },
                )
                return

            if method == "ping":
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {}})
                return

            if method == "tools/list":
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
                return

            if method == "tools/call":
                tname = params.get("name", "")
                targs = params.get("arguments") or {}
                try:
                    res = execute_tool(router_base, tname, targs)
                    self.send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
                                "isError": False,
                            },
                        },
                    )
                except Exception as e:
                    self.send_json(
                        200,
                        {
                            "jsonrpc": "2.0",
                            "id": req_id,
                            "result": {
                                "content": [{"type": "text", "text": f"Error calling {tname}: {e}"}],
                                "isError": True,
                            },
                        },
                    )
                return

            self.send_json(
                200,
                {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}},
            )

    return McpHandler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("WORKERS_MCP_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("WORKERS_MCP_PORT", "9901")))
    ap.add_argument("--router-url", default=os.environ.get("HOMELAB_ROUTER_URL", "http://127.0.0.1:9900"))
    args = ap.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(args.router_url))
    print(f"homelab-workers-mcp listening on http://{args.host}:{args.port}/mcp (router={args.router_url})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down homelab-workers-mcp.")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
