#!/usr/bin/env python3
"""Zero-dependency Streamable HTTP MCP server for Codex-style isolated git worktrees.

Lets local models (Qwen4 / LegoReview) or Antigravity create disposable git
worktrees, run bounded test/lint checks inside them, inspect clean diffs, and
tear them down without ever mutating your main working tree directly.

Security boundary: only allows repositories inside ALLOWED_ROOTS (default: ~/projects).

Tools exposed via MCP (POST /mcp):
  - create_worktree : git worktree add -b agent/<task> under ~/.local/state/homelab/worktrees/
  - list_worktrees  : git worktree list
  - show_diff       : git status --short + git diff in a worktree
  - run_check       : run a bounded verification command (60s timeout) inside a worktree
  - remove_worktree : cleanly remove a disposable worktree

Usage:
  ./gateway/repo_worktree_mcp.py --port 9904
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "homelab-worktree", "version": "0.1.0"}
ALLOWED_ROOT = Path(os.environ.get("HOMELAB_REPOS_ROOT", str(Path.home() / "projects"))).resolve()
WORKTREES_DIR = Path(os.environ.get("HOMELAB_WORKTREES_DIR", str(Path.home() / ".local" / "state" / "homelab" / "worktrees"))).resolve()

TOOLS = [
    {
        "name": "create_worktree",
        "description": "Create an isolated git worktree on a new branch `agent/<task_name>` for safe, reviewable coding.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string", "description": "Path to a git repository inside ~/projects (e.g. '/home/lab/projects/homelab')."},
                "task_name": {"type": "string", "description": "Short slug for the branch/worktree (alphanumeric, hyphens, underscores)."},
                "base_ref": {"type": "string", "description": "Base git ref (default: HEAD).", "default": "HEAD"},
            },
            "required": ["repo_path", "task_name"],
        },
    },
    {
        "name": "list_worktrees",
        "description": "List all git worktrees for a repository.",
        "inputSchema": {
            "type": "object",
            "properties": {"repo_path": {"type": "string"}},
            "required": ["repo_path"],
        },
    },
    {
        "name": "show_diff",
        "description": "Show `git status --short` and `git diff` inside an isolated worktree.",
        "inputSchema": {
            "type": "object",
            "properties": {"worktree_path": {"type": "string"}},
            "required": ["worktree_path"],
        },
    },
    {
        "name": "run_check",
        "description": "Run a bounded verification/test command (60s timeout) inside an isolated worktree.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "worktree_path": {"type": "string"},
                "command": {"type": "string", "description": "Shell command to run inside the worktree (e.g. 'pytest -q' or 'python3 -m py_compile ...')."},
            },
            "required": ["worktree_path", "command"],
        },
    },
    {
        "name": "remove_worktree",
        "description": "Remove a disposable worktree created under ~/.local/state/homelab/worktrees/.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_path": {"type": "string"},
                "worktree_path": {"type": "string"},
            },
            "required": ["repo_path", "worktree_path"],
        },
    },
]


def _check_repo(path_str: str) -> Path:
    p = Path(os.path.expanduser(path_str)).resolve()
    if not (p == ALLOWED_ROOT or ALLOWED_ROOT in p.parents):
        raise PermissionError(f"Repository must be inside {ALLOWED_ROOT}: {p}")
    if not (p / ".git").exists():
        raise ValueError(f"Not a git repository: {p}")
    return p


def _check_worktree(path_str: str) -> Path:
    p = Path(os.path.expanduser(path_str)).resolve()
    if not (WORKTREES_DIR in p.parents):
        raise PermissionError(f"Worktree must be inside {WORKTREES_DIR}: {p}")
    if not p.exists():
        raise FileNotFoundError(f"Worktree does not exist: {p}")
    return p


def _run(cmd: list[str] | str, cwd: Path, timeout: float = 60.0, shell: bool = False) -> dict:
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, shell=shell)
    return {
        "exit_code": proc.returncode,
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "stdout": proc.stdout[:16000],
        "stderr": proc.stderr[:4000],
    }


def execute_tool(name: str, args: dict) -> dict:
    if name == "create_worktree":
        repo = _check_repo(args["repo_path"])
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", args["task_name"]).strip("-")[:48]
        if not slug:
            raise ValueError("Invalid task_name")
        base_ref = args.get("base_ref") or "HEAD"
        branch = f"agent/{slug}"
        WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
        wt_path = WORKTREES_DIR / f"{repo.name}-{slug}"
        res = _run(["git", "worktree", "add", "-b", branch, str(wt_path), base_ref], cwd=repo)
        if res["exit_code"] != 0:
            raise RuntimeError(res["stderr"] or res["stdout"])
        return {"repo": str(repo), "branch": branch, "worktree_path": str(wt_path), **res}

    if name == "list_worktrees":
        repo = _check_repo(args["repo_path"])
        return _run(["git", "worktree", "list"], cwd=repo)

    if name == "show_diff":
        wt = _check_worktree(args["worktree_path"])
        st = _run(["git", "status", "--short"], cwd=wt)
        df = _run(["git", "diff"], cwd=wt)
        return {"worktree_path": str(wt), "status": st["stdout"], "diff": df["stdout"]}

    if name == "run_check":
        wt = _check_worktree(args["worktree_path"])
        return {"worktree_path": str(wt), **_run(args["command"], cwd=wt, timeout=60.0, shell=True)}

    if name == "remove_worktree":
        repo = _check_repo(args["repo_path"])
        wt = _check_worktree(args["worktree_path"])
        res = _run(["git", "worktree", "remove", "--force", str(wt)], cwd=repo)
        if res["exit_code"] != 0:
            raise RuntimeError(res["stderr"] or res["stdout"])
        return {"removed": str(wt), **res}

    raise ValueError(f"Unknown tool: {name}")


class McpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args):
        sys.stderr.write(f"[worktree-mcp] {self.address_string()} - {fmt % args}\n")

    def send_json(self, code: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok", "allowed_root": str(ALLOWED_ROOT), "worktrees_dir": str(WORKTREES_DIR), "tools": [t["name"] for t in TOOLS]})
            return
        self.send_json(405, {"error": "Use POST /mcp"})

    def do_POST(self):
        if self.path not in ("/mcp", "/"):
            self.send_json(404, {"error": f"Unknown path: {self.path}"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        req = json.loads((self.rfile.read(length) if length > 0 else b"{}").decode("utf-8"))
        req_id, method, params = req.get("id"), req.get("method", ""), req.get("params") or {}
        if req_id is None and method.startswith("notifications/"):
            self.send_response(202); self.send_header("Content-Length", "0"); self.end_headers(); return
        if method == "initialize":
            self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}}, "serverInfo": SERVER_INFO}}); return
        if method == "ping":
            self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {}}); return
        if method == "tools/list":
            self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}); return
        if method == "tools/call":
            try:
                out = execute_tool(params.get("name", ""), params.get("arguments") or {})
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}], "isError": False}})
            except Exception as e:
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}})
            return
        self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9904)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), McpHandler)
    print(f"homelab-worktree-mcp listening on http://{args.host}:{args.port}/mcp", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
