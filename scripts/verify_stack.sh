#!/usr/bin/env bash
# Automated end-to-end verification suite for the homelab stack.
# Checks live service health, router roles, MCP initialize + tools/list across
# all 4 local MCP servers, Open Terminal Antigravity discovery, and routing eval.
#
# Usage:
#   ./scripts/verify_stack.sh            # verifies currently running stack
#   ./scripts/verify_stack.sh --strict   # exits non-zero if any check fails
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
STRICT=0
[[ "${1:-}" == "--strict" ]] && STRICT=1

python3 - "$REPO" "$STRICT" <<'EOF'
import json, os, subprocess, sys, urllib.request
from pathlib import Path

repo = Path(sys.argv[1])
strict = bool(int(sys.argv[2]))

results = []

def record(name: str, ok: bool, detail: str):
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name:24s} {detail}")

def get_json(url: str, headers=None, payload=None, timeout: float = 5.0):
    h = {"Accept": "application/json"}
    if headers:
        h.update(headers)
    data = None
    if payload is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

# 1. Core HTTP /health checks
health_targets = [
    ("open-webui (:8080)", "http://127.0.0.1:8080/health"),
    ("router (:9900)", "http://127.0.0.1:9900/health"),
    ("open-terminal (:8001)", "http://127.0.0.1:8001/health"),
    ("whisper (:8002)", "http://127.0.0.1:8002/health"),
    ("qwen4 (:9932)", "http://127.0.0.1:9932/health"),
]
for label, url in health_targets:
    try:
        d = get_json(url, timeout=3.0)
        record(label, True, f"ok ({str(d)[:70]})")
    except Exception as e:
        record(label, False, str(e))

# 2. Router /v1/models
try:
    models = [m["id"] for m in get_json("http://127.0.0.1:9900/v1/models")["data"]]
    ok = {"homelab/auto", "homelab/general", "homelab/creative", "homelab/review", "homelab/fast"}.issubset(set(models))
    record("router /v1/models", ok, f"{len(models)} roles: {models}")
except Exception as e:
    record("router /v1/models", False, str(e))

# 3. MCP servers (initialize + tools/list)
mcp_targets = [
    ("mcp:workers (:9901)", "http://127.0.0.1:9901/mcp", {"list_local_roles", "delegate_local", "parallel_local", "execute_local_in_worktree"}),
    ("mcp:data (:9902)", "http://127.0.0.1:9902/mcp", {"inspect_dataset", "run_analysis"}),
    ("mcp:browser (:9903)", "http://127.0.0.1:9903/mcp", {"browse_read", "browse_screenshot"}),
    ("mcp:worktree (:9904)", "http://127.0.0.1:9904/mcp", {"create_worktree", "list_worktrees", "show_diff", "run_check", "remove_worktree"}),
]
for label, url, expected in mcp_targets:
    try:
        init = get_json(url, payload={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        tl = get_json(url, payload={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {t["name"] for t in tl["result"]["tools"]}
        ok = expected.issubset(names)
        record(label, ok, f"tools={sorted(names)}")
    except Exception as e:
        record(label, False, str(e))

# 4. Open Terminal Antigravity-only check
key_file = Path.home() / ".config" / "homelab" / "open-terminal-key"
if key_file.exists():
    try:
        key = key_file.read_text().strip()
        agents = get_json("http://127.0.0.1:8001/agents", headers={"Authorization": f"Bearer {key}"}, timeout=10.0)
        avail = {a["id"]: len(a.get("models", [])) for a in agents.get("agents", []) if a.get("available")}
        ok = "antigravity" in avail and "pi" not in avail
        record("open-terminal agents", ok, f"available={avail}")
    except Exception as e:
        record("open-terminal agents", False, str(e))
else:
    record("open-terminal agents", False, f"missing key file {key_file}")

# 5. Antigravity MCP, orchestration skill, and always-on global rule check
agy_cfg = Path.home() / ".gemini" / "config"
mcp_cfg = agy_cfg / "mcp_config.json"
skill_md = agy_cfg / "skills" / "local-orchestration" / "SKILL.md"
rules_md = agy_cfg / "GEMINI.md"
try:
    data = json.loads(mcp_cfg.read_text(encoding="utf-8")) if mcp_cfg.exists() and mcp_cfg.read_text(encoding="utf-8").strip() else {}
    url = ((data.get("mcpServers") or {}).get("homelab-workers") or {}).get("url")
    ok = url == "http://127.0.0.1:9901/mcp" and skill_md.exists() and rules_md.exists()
    record(
        "antigravity local-first",
        ok,
        f"mcp={url or 'missing'}, skill={'ok' if skill_md.exists() else 'missing'}, rules={'ok' if rules_md.exists() else 'missing'}",
    )
except Exception as e:
    record("antigravity local-first", False, str(e))

# 6. Offline routing accuracy eval
try:
    p = subprocess.run([str(repo / "benchmarks" / "eval_routing.py")], capture_output=True, text=True, timeout=15)
    last = (p.stdout.strip().splitlines() or [""])[-1]
    record("eval_routing.py", p.returncode == 0, last)
except Exception as e:
    record("eval_routing.py", False, str(e))

n_pass = sum(1 for _, ok, _ in results if ok)
print(f"\nSummary: {n_pass}/{len(results)} checks passed")
if strict and n_pass != len(results):
    sys.exit(1)
EOF
