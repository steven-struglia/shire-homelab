#!/usr/bin/env python3
"""Bounded local agentic executor inside an isolated git worktree (Level B orchestration).

Allows a frontier planner to hand a well-scoped coding task + deterministic
verification command to a local homelab model. The local model runs a bounded
read_file / edit_file / write_file / run_check loop inside a disposable git
worktree and returns only the final `git diff`, verification result, and
execution metrics (steps, tokens, tok/s, wall time).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

ALLOWED_ROOT = Path(os.environ.get("HOMELAB_REPOS_ROOT", str(Path.home() / "projects"))).resolve()
WORKTREES_DIR = Path(
    os.environ.get("HOMELAB_WORKTREES_DIR", str(Path.home() / ".local" / "state" / "homelab" / "worktrees"))
).resolve()

LOCAL_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file inside the worktree with 1-indexed line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside the repo (e.g. 'gateway/router.py')."},
                    "start_line": {"type": "integer", "default": 1},
                    "end_line": {"type": "integer", "default": 200},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace an exact unique substring in a file inside the worktree.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside the repo."},
                    "target": {"type": "string", "description": "Exact existing text to replace (must match uniquely)."},
                    "replacement": {"type": "string", "description": "Replacement text."},
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file inside the worktree.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside the repo."},
                    "content": {"type": "string", "description": "Full file contents."},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_check",
            "description": "Run a shell test/lint/verification command inside the worktree (30s timeout).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run (e.g. 'python3 -m unittest ...')."},
                },
                "required": ["command"],
            },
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


def _resolve_in_wt(wt: Path, rel_path: str) -> Path:
    candidate = (wt / rel_path).resolve()
    if not (candidate == wt or wt in candidate.parents):
        raise PermissionError(f"Path escapes worktree: {rel_path}")
    return candidate


def _run_cmd(cmd: list[str] | str, cwd: Path, timeout: float = 30.0, shell: bool = False) -> dict:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, shell=shell)
        return {
            "exit_code": proc.returncode,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "stdout": proc.stdout[:12000],
            "stderr": proc.stderr[:4000],
        }
    except subprocess.TimeoutExpired as e:
        return {
            "exit_code": -1,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "stdout": (e.stdout or "")[:4000] if isinstance(e.stdout, str) else "",
            "stderr": f"Command timed out after {timeout}s",
        }


def _exec_local_tool(wt: Path, name: str, args: dict) -> tuple[bool, str]:
    try:
        if name == "read_file":
            p = _resolve_in_wt(wt, args["path"])
            if not p.exists():
                return False, f"File not found: {args['path']}"
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            s = max(1, int(args.get("start_line") or 1))
            e = min(len(lines), int(args.get("end_line") or (s + 199)))
            numbered = [f"{i}: {lines[i - 1]}" for i in range(s, e + 1)]
            header = f"[{args['path']} lines {s}-{e} of {len(lines)}]\n"
            return True, header + "\n".join(numbered)

        if name == "edit_file":
            p = _resolve_in_wt(wt, args["path"])
            if not p.exists():
                return False, f"File not found: {args['path']}"
            text = p.read_text(encoding="utf-8")
            target = args["target"]
            replacement = args["replacement"]
            count = text.count(target)
            if count == 0:
                return False, f"Target substring not found in {args['path']}. Re-read the exact lines before editing."
            if count > 1:
                return False, f"Target substring matched {count} times in {args['path']}. Include more surrounding lines."
            p.write_text(text.replace(target, replacement, 1), encoding="utf-8")
            return True, f"Updated {args['path']} (1 replacement applied)."

        if name == "write_file":
            p = _resolve_in_wt(wt, args["path"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(args["content"], encoding="utf-8")
            return True, f"Wrote {args['path']} ({len(args['content'])} bytes)."

        if name == "run_check":
            res = _run_cmd(args["command"], cwd=wt, timeout=30.0, shell=True)
            ok = res["exit_code"] == 0
            return ok, json.dumps(res)

        return False, f"Unknown tool: {name}"
    except Exception as e:
        return False, f"Error in {name}: {e}"


def _chat_completion(router_base: str, payload: dict, timeout: float = 120.0) -> tuple[dict, dict]:
    req = urllib.request.Request(
        f"{router_base.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer homelab-workers-mcp",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8")), dict(resp.headers.items())


def execute_in_worktree(
    router_base: str,
    repo_path: str,
    task: str,
    *,
    role: str = "homelab/general",
    task_name: str = "exec",
    verify_command: str = "",
    base_ref: str = "HEAD",
    max_steps: int = 8,
    timeout_s: float = 120.0,
    max_tokens: int = 2048,
    enable_thinking: bool = False,
    keep_worktree: bool = False,
) -> dict:
    repo = _check_repo(repo_path)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", task_name).strip("-")[:36] or "exec"
    WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
    wt = WORKTREES_DIR / f"{repo.name}-{slug}-{int(time.time() * 1000) % 1000000}"

    add_res = _run_cmd(["git", "worktree", "add", "--detach", str(wt), base_ref], cwd=repo, timeout=30.0)
    if add_res["exit_code"] != 0:
        raise RuntimeError(f"Failed to create worktree: {add_res['stderr'] or add_res['stdout']}")

    t_start = time.perf_counter()
    trace: list[dict] = []
    total_prompt = 0
    total_completion = 0
    gen_time_s = 0.0
    edit_failures = 0
    final_summary = ""
    backend_used = "unknown"
    upstream_model = "unknown"

    sys_prompt = (
        "You are a focused local coding subagent running inside an isolated git worktree.\n"
        "Use read_file, edit_file, write_file, and run_check to complete the task cleanly.\n"
        "Rules:\n"
        "1. Always read the relevant lines before editing.\n"
        "2. Make minimal, exact edits with edit_file.\n"
        "3. Run the verification command (if provided) before finishing.\n"
        "4. Once verified, stop calling tools and give a concise 2-3 sentence summary."
    )
    user_prompt = task
    if verify_command:
        user_prompt += f"\n\nVerification command (must exit 0):\n`{verify_command}`"

    messages: list[dict] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user_prompt},
    ]

    try:
        steps_used = 0
        for step in range(1, max(1, int(max_steps)) + 1):
            if time.perf_counter() - t_start > timeout_s:
                trace.append({"step": step, "event": "timeout"})
                break

            steps_used = step
            payload = {
                "model": role,
                "messages": messages,
                "tools": LOCAL_TOOLS,
                "tool_choice": "auto",
                "max_tokens": int(max_tokens),
                "temperature": 0.1,
                "chat_template_kwargs": {"enable_thinking": bool(enable_thinking)},
            }
            t_call = time.perf_counter()
            data, hdrs = _chat_completion(router_base, payload, timeout=min(120.0, timeout_s))
            dt = time.perf_counter() - t_call

            backend_used = hdrs.get("X-Homelab-Backend", backend_used)
            upstream_model = hdrs.get("X-Homelab-Upstream-Model", data.get("model", upstream_model))
            usage = data.get("usage") or {}
            pt = int(usage.get("prompt_tokens") or 0)
            ct = int(usage.get("completion_tokens") or 0)
            total_prompt += pt
            total_completion += ct
            gen_time_s += dt

            msg = (data.get("choices") or [{}])[0].get("message") or {}
            tool_calls = msg.get("tool_calls") or []
            content = (msg.get("content") or msg.get("reasoning_content") or "").strip()

            assistant_entry: dict = {"role": "assistant", "content": msg.get("content") or ""}
            if tool_calls:
                assistant_entry["tool_calls"] = tool_calls
            messages.append(assistant_entry)

            if not tool_calls:
                final_summary = content
                trace.append({"step": step, "event": "done", "prompt_tokens": pt, "completion_tokens": ct, "elapsed_s": round(dt, 2)})
                break

            step_tools = []
            for tc in tool_calls:
                fn = tc.get("function") or {}
                tname = fn.get("name", "")
                raw_args = fn.get("arguments", "{}")
                try:
                    targs = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                except Exception as e:
                    targs = {}
                    ok, out = False, f"Invalid JSON arguments: {e}"
                else:
                    ok, out = _exec_local_tool(wt, tname, targs)
                if tname == "edit_file" and not ok:
                    edit_failures += 1
                step_tools.append({"tool": tname, "ok": ok})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{step}"),
                    "name": tname,
                    "content": out[:12000],
                })
            trace.append({
                "step": step,
                "tools": step_tools,
                "prompt_tokens": pt,
                "completion_tokens": ct,
                "elapsed_s": round(dt, 2),
            })

        verify_result = None
        passed = None
        if verify_command:
            verify_result = _run_cmd(verify_command, cwd=wt, timeout=60.0, shell=True)
            passed = verify_result["exit_code"] == 0

        status_out = _run_cmd(["git", "status", "--short"], cwd=wt, timeout=15.0)["stdout"]
        diff_out = _run_cmd(["git", "diff"], cwd=wt, timeout=15.0)["stdout"]

        wall_s = round(time.perf_counter() - t_start, 2)
        avg_tps = round(total_completion / gen_time_s, 1) if gen_time_s > 0 else 0.0

        return {
            "role": role,
            "backend": backend_used,
            "upstream_model": upstream_model,
            "passed": passed,
            "steps_used": steps_used,
            "max_steps": max_steps,
            "edit_failures": edit_failures,
            "wall_time_s": wall_s,
            "local_usage": {
                "prompt_tokens": total_prompt,
                "completion_tokens": total_completion,
                "total_tokens": total_prompt + total_completion,
                "avg_gen_tps": avg_tps,
            },
            "verify_result": verify_result,
            "git_status": status_out,
            "diff": diff_out,
            "summary": final_summary,
            "trace": trace,
            "worktree_path": str(wt) if keep_worktree else None,
        }
    finally:
        if not keep_worktree:
            _run_cmd(["git", "worktree", "remove", "--force", str(wt)], cwd=repo, timeout=30.0)
