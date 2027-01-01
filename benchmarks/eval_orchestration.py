#!/usr/bin/env python3
"""Benchmark Level A (stateless single-shot delegation) vs. Level B (bounded
worktree agent loop) on real coding tasks against gateway/router.py.

Measures:
  - Output quality: independent deterministic verification suite (Pass/Fail)
  - Frontier token use & estimated cost (exact bytes crossing the frontier boundary,
    estimated at 4 chars/token and $3/1M input, $15/1M output)
  - Local token use, generation TPS, wall-clock time, steps, and edit retries

Usage:
  ./benchmarks/eval_orchestration.py
  ./benchmarks/eval_orchestration.py --role homelab/general --max-steps 8
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "gateway"))

from local_executor import WORKTREES_DIR, _run_cmd, execute_in_worktree  # noqa: E402

FRONTIER_IN_PER_1M = 3.00
FRONTIER_OUT_PER_1M = 15.00


def est_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4) if text else 0


def est_cost_usd(in_tok: int, out_tok: int) -> float:
    return round((in_tok / 1_000_000) * FRONTIER_IN_PER_1M + (out_tok / 1_000_000) * FRONTIER_OUT_PER_1M, 6)


TASKS = [
    {
        "id": "json_body_validation",
        "file": "gateway/router.py",
        "task": (
            "In gateway/router.py inside RouterHandler.do_POST:\n"
            "1. Parse Content-Length safely: if it is not a valid non-negative integer, return HTTP 400 with JSON {\"error\": {\"message\": \"Invalid Content-Length\"}}.\n"
            "2. After json.loads(raw_body.decode('utf-8')), verify isinstance(payload, dict); if not (e.g. JSON list [], null, or string), return HTTP 400 with JSON {\"error\": {\"message\": \"JSON body must be an object\"}}.\n"
            "Keep all existing behavior unchanged."
        ),
        "verify_command": (
            "python3 -c \""
            "import http.client, json, threading, sys; from pathlib import Path; sys.path.insert(0, 'gateway'); "
            "import router; cfg = router.load_config(Path('configs/router/routes.toml')); "
            "srv = router.ThreadingHTTPServer(('127.0.0.1', 0), router.make_handler(cfg)); "
            "port = srv.server_address[1]; "
            "t = threading.Thread(target=srv.serve_forever, daemon=True); t.start(); "
            "c = http.client.HTTPConnection('127.0.0.1', port, timeout=5); "
            "c.request('POST', '/v1/chat/completions', body='[]', headers={'Content-Type': 'application/json'}); "
            "r1 = c.getresponse(); b1 = r1.read(); assert r1.status == 400, f'list expected 400 got {r1.status}: {b1}'; json.loads(b1); "
            "c.request('POST', '/v1/chat/completions', body='null', headers={'Content-Type': 'application/json'}); "
            "r2 = c.getresponse(); b2 = r2.read(); assert r2.status == 400, f'null expected 400 got {r2.status}: {b2}'; json.loads(b2); "
            "c.request('POST', '/v1/chat/completions', body='{}', headers={'Content-Type': 'application/json', 'Content-Length': 'abc'}); "
            "r3 = c.getresponse(); b3 = r3.read(); assert r3.status == 400, f'bad cl expected 400 got {r3.status}: {b3}'; json.loads(b3); "
            "srv.shutdown(); print('PASS json_body_validation')"
            "\" && ./benchmarks/eval_routing.py"
        ),
    },
    {
        "id": "url_query_strip",
        "file": "gateway/router.py",
        "task": (
            "In gateway/router.py inside RouterHandler.do_GET and RouterHandler.do_POST:\n"
            "Normalize self.path by stripping any query string and trailing slash using "
            "urllib.parse.urlsplit(self.path).path.rstrip('/') or '/' before route matching "
            "(and use that normalized path when computing sub_path in do_POST).\n"
            "Keep all existing routes and responses unchanged."
        ),
        "verify_command": (
            "python3 -c \""
            "import http.client, json, threading, sys; from pathlib import Path; sys.path.insert(0, 'gateway'); "
            "import router; cfg = router.load_config(Path('configs/router/routes.toml')); "
            "srv = router.ThreadingHTTPServer(('127.0.0.1', 0), router.make_handler(cfg)); "
            "port = srv.server_address[1]; "
            "t = threading.Thread(target=srv.serve_forever, daemon=True); t.start(); "
            "c = http.client.HTTPConnection('127.0.0.1', port, timeout=5); "
            "c.request('GET', '/v1/models?foo=1'); r1 = c.getresponse(); b1 = r1.read(); "
            "assert r1.status == 200, f'models?foo=1 expected 200 got {r1.status}: {b1}'; "
            "c.request('GET', '/health/'); r2 = c.getresponse(); b2 = r2.read(); "
            "assert r2.status == 200, f'health/ expected 200 got {r2.status}: {b2}'; "
            "c.request('GET', '/nope?x=1'); r3 = c.getresponse(); b3 = r3.read(); "
            "assert r3.status == 404, f'nope expected 404 got {r3.status}'; "
            "srv.shutdown(); print('PASS url_query_strip')"
            "\" && ./benchmarks/eval_routing.py"
        ),
    },
]


def call_router_once(router_base: str, role: str, system_prompt: str, user_prompt: str, max_tokens: int = 2048) -> tuple[dict, float, dict]:
    payload = {
        "model": role,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.1,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{router_base.rstrip('/')}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer homelab-eval",
        },
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        hdrs = dict(resp.headers.items())
    return data, time.perf_counter() - t0, hdrs


def extract_json_object(text: str) -> dict | None:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    cand = m.group(1) if m else text
    try:
        obj = json.loads(cand)
        return obj if isinstance(obj, dict) else None
    except Exception:
        start = cand.find("{")
        end = cand.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(cand[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
        return None


def run_level_a(router_base: str, role: str, spec: dict) -> dict:
    """Level A: frontier reads full file, sends context in 1 stateless delegate_local call,
    applies the returned edit in a worktree, and runs verification."""
    WORKTREES_DIR.mkdir(parents=True, exist_ok=True)
    wt = WORKTREES_DIR / f"eval-a-{spec['id']}-{int(time.time() * 1000) % 1000000}"
    add_res = _run_cmd(["git", "worktree", "add", "--detach", str(wt), "HEAD"], cwd=REPO, timeout=30.0)
    if add_res["exit_code"] != 0:
        raise RuntimeError(add_res["stderr"])

    t0 = time.perf_counter()
    try:
        file_text = (wt / spec["file"]).read_text(encoding="utf-8")
        sys_prompt = (
            "You are a concise local code-editing worker. Return ONLY a JSON object with keys "
            "\"edits\": [{\"target\": \"<exact existing substring>\", \"replacement\": \"<new substring>\"}]. "
            "No markdown explanation outside the JSON."
        )
        user_prompt = f"{spec['task']}\n\nFull file ({spec['file']}):\n```python\n{file_text}\n```"

        data, dt, hdrs = call_router_once(router_base, role, sys_prompt, user_prompt, max_tokens=2048)
        usage = data.get("usage") or {}
        pt = int(usage.get("prompt_tokens") or 0)
        ct = int(usage.get("completion_tokens") or 0)
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        raw_out = (msg.get("content") or msg.get("reasoning_content") or "").strip()

        parsed = extract_json_object(raw_out)
        edits = (parsed or {}).get("edits") if isinstance(parsed, dict) else None
        apply_ok = False
        apply_err = ""
        if isinstance(edits, list) and edits:
            updated = file_text
            ok_all = True
            for e in edits:
                tgt = (e or {}).get("target", "")
                rep = (e or {}).get("replacement", "")
                if not tgt or updated.count(tgt) != 1:
                    ok_all = False
                    apply_err = f"target match count={updated.count(tgt) if tgt else 0}"
                    break
                updated = updated.replace(tgt, rep, 1)
            if ok_all:
                (wt / spec["file"]).write_text(updated, encoding="utf-8")
                apply_ok = True
        else:
            apply_err = "invalid JSON / missing edits list"

        verify = _run_cmd(spec["verify_command"], cwd=wt, timeout=60.0, shell=True) if apply_ok else {
            "exit_code": 1, "elapsed_s": 0.0, "stdout": "", "stderr": f"patch apply failed: {apply_err}"
        }
        passed = apply_ok and verify["exit_code"] == 0
        wall_s = round(time.perf_counter() - t0, 2)
        tps = round(ct / dt, 1) if dt > 0 else 0.0

        # Frontier boundary tokens in Level A:
        #   Input : reads full file + receives worker output + receives verify output
        #   Output: sends delegate_local args (task + file context) + applies edit
        f_in = est_tokens(file_text) + est_tokens(raw_out) + est_tokens(verify["stdout"] + verify["stderr"])
        f_out = est_tokens(spec["task"]) + est_tokens(raw_out)

        return {
            "level": "A",
            "task_id": spec["id"],
            "passed": passed,
            "apply_ok": apply_ok,
            "apply_err": apply_err,
            "steps_used": 1,
            "edit_failures": 0 if apply_ok else 1,
            "wall_time_s": wall_s,
            "local_prompt_tokens": pt,
            "local_completion_tokens": ct,
            "local_tps": tps,
            "frontier_in_tokens_est": f_in,
            "frontier_out_tokens_est": f_out,
            "frontier_total_tokens_est": f_in + f_out,
            "frontier_cost_usd_est": est_cost_usd(f_in, f_out),
            "upstream_model": hdrs.get("X-Homelab-Upstream-Model", data.get("model", "unknown")),
            "verify_exit": verify["exit_code"],
            "verify_err": (verify["stderr"] or verify["stdout"])[:300],
        }
    finally:
        _run_cmd(["git", "worktree", "remove", "--force", str(wt)], cwd=REPO, timeout=30.0)


def run_level_b(router_base: str, role: str, spec: dict, max_steps: int) -> dict:
    """Level B: frontier sends only task spec + verify_command; local agent runs
    read/edit/test loop in an isolated worktree and returns compact diff + result."""
    res = execute_in_worktree(
        router_base,
        repo_path=str(REPO),
        task=spec["task"],
        verify_command=spec["verify_command"],
        role=role,
        task_name=f"eval-b-{spec['id']}",
        max_steps=max_steps,
        timeout_s=120.0,
        keep_worktree=False,
    )
    lu = res["local_usage"]
    vr = res.get("verify_result") or {}
    # Frontier boundary tokens in Level B:
    #   Output: 1 MCP call with task spec + verify_command
    #   Input : returned compact git diff + verify stdout/stderr + 2-sentence summary
    f_out = est_tokens(spec["task"] + spec["verify_command"]) + 40
    f_in = est_tokens(res.get("diff", "") + res.get("summary", "") + vr.get("stdout", "") + vr.get("stderr", ""))

    return {
        "level": "B",
        "task_id": spec["id"],
        "passed": bool(res["passed"]),
        "steps_used": res["steps_used"],
        "edit_failures": res["edit_failures"],
        "wall_time_s": res["wall_time_s"],
        "local_prompt_tokens": lu["prompt_tokens"],
        "local_completion_tokens": lu["completion_tokens"],
        "local_tps": lu["avg_gen_tps"],
        "frontier_in_tokens_est": f_in,
        "frontier_out_tokens_est": f_out,
        "frontier_total_tokens_est": f_in + f_out,
        "frontier_cost_usd_est": est_cost_usd(f_in, f_out),
        "upstream_model": res["upstream_model"],
        "verify_exit": vr.get("exit_code", -1),
        "verify_err": (vr.get("stderr") or vr.get("stdout") or "")[:300],
        "trace": res["trace"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--router-url", default="http://127.0.0.1:9900")
    ap.add_argument("--role", default="homelab/general")
    ap.add_argument("--max-steps", type=int, default=8)
    args = ap.parse_args()

    rows = []
    for spec in TASKS:
        print(f"=== Task: {spec['id']} ===", flush=True)
        ra = run_level_a(args.router_url, args.role, spec)
        print(f"  [Level A] pass={ra['passed']} wall={ra['wall_time_s']}s local_tps={ra['local_tps']} frontier_tok~{ra['frontier_total_tokens_est']} (${ra['frontier_cost_usd_est']:.5f})", flush=True)
        rb = run_level_b(args.router_url, args.role, spec, max_steps=args.max_steps)
        print(f"  [Level B] pass={rb['passed']} steps={rb['steps_used']} edit_err={rb['edit_failures']} wall={rb['wall_time_s']}s local_tps={rb['local_tps']} frontier_tok~{rb['frontier_total_tokens_est']} (${rb['frontier_cost_usd_est']:.5f})", flush=True)
        rows.extend([ra, rb])

    print("\n--- Summary Table (Level A vs Level B) ---")
    hdr = f"{'TASK':22s} {'LVL':3s} {'PASS':5s} {'STEPS':5s} {'WALL(s)':7s} {'LOC_TOK':8s} {'LOC_TPS':7s} {'FRNT_TOK':9s} {'FRNT_USD':9s}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        loc_tok = r["local_prompt_tokens"] + r["local_completion_tokens"]
        print(
            f"{r['task_id']:22s} {r['level']:3s} {str(r['passed']):5s} {r['steps_used']:5d} "
            f"{r['wall_time_s']:7.2f} {loc_tok:8d} {r['local_tps']:7.1f} "
            f"{r['frontier_total_tokens_est']:9d} ${r['frontier_cost_usd_est']:8.5f}"
        )

    a_rows = [r for r in rows if r["level"] == "A"]
    b_rows = [r for r in rows if r["level"] == "B"]
    a_ftok = sum(r["frontier_total_tokens_est"] for r in a_rows)
    b_ftok = sum(r["frontier_total_tokens_est"] for r in b_rows)
    a_cost = sum(r["frontier_cost_usd_est"] for r in a_rows)
    b_cost = sum(r["frontier_cost_usd_est"] for r in b_rows)
    pct = round(100.0 * (1.0 - (b_ftok / a_ftok)), 1) if a_ftok else 0.0
    print(f"\nPass rate : Level A = {sum(r['passed'] for r in a_rows)}/{len(a_rows)} | Level B = {sum(r['passed'] for r in b_rows)}/{len(b_rows)}")
    print(f"Frontier  : Level A ~{a_ftok} tok (${a_cost:.5f}) -> Level B ~{b_ftok} tok (${b_cost:.5f})  [{pct}% frontier token reduction]")

    out_dir = REPO / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    model_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", rows[0]["upstream_model"] if rows else "unknown")
    out_file = out_dir / f"orchestration_ab_{model_slug}_{int(time.time())}.json"
    out_file.write_text(json.dumps({"role": args.role, "max_steps": args.max_steps, "results": rows}, indent=2) + "\n", encoding="utf-8")
    print(f"Saved report -> {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
