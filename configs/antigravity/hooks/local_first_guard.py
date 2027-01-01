#!/usr/bin/env python3
import json
import os
import sys
import urllib.request
from pathlib import Path


def find_git_repo(target: Path, allowed_root: Path) -> Path | None:
    """Return repo path if target is strictly inside allowed_root and target or an ancestor up to allowed_root contains .git."""
    try:
        target_resolved = target.resolve()
        allowed_resolved = allowed_root.resolve()
        if not target_resolved.is_relative_to(allowed_resolved):
            return None
        current = target_resolved
        while True:
            if (current / ".git").exists():
                return current
            if current == allowed_resolved:
                return None
            parent = current.parent
            if parent == current:
                return None
            current = parent
    except Exception:
        return None
    return None


def workers_healthy(workers_url: str, router_url: str, timeout: float = 0.8) -> bool:
    """Check if workers and router are healthy."""
    try:
        req_w = urllib.request.Request(workers_url)
        with urllib.request.urlopen(req_w, timeout=timeout) as resp_w:
            if resp_w.status != 200:
                return False

        req_r = urllib.request.Request(router_url)
        with urllib.request.urlopen(req_r, timeout=timeout) as resp_r:
            if resp_r.status != 200:
                return False
            data = json.loads(resp_r.read())

        backends = data.get("backends", {})
        if not isinstance(backends, dict) or not backends:
            return False

        for backend_info in backends.values():
            if isinstance(backend_info, dict):
                if backend_info.get("ok") is True and backend_info.get("circuit_open") is False:
                    return True
        return False
    except Exception:
        return False


def evaluate(payload: dict) -> dict:
    """Evaluate the payload and return allow/deny decision."""
    try:
        tool_call = payload.get("toolCall", {})
        name = tool_call.get("name", "")

        # 1. Only guard edit_file and write_file
        if name not in ("edit_file", "write_file"):
            return {"decision": "allow"}

        # 2. Check bypass env var or file
        if os.environ.get("LOCAL_FIRST_GUARD_BYPASS") == "1":
            return {"decision": "allow"}

        bypass_file = os.environ.get(
            "LOCAL_FIRST_GUARD_BYPASS_FILE",
            str(Path.home() / ".local/state/homelab/allow-frontier-edit"),
        )
        if Path(bypass_file).exists():
            return {"decision": "allow"}

        # 3. Check Path arg
        args = tool_call.get("args", {})
        path_str = args.get("Path", "")
        if not path_str:
            return {"decision": "allow"}

        # 4. Resolve target and check git repo
        allowed_root_str = os.environ.get(
            "HOMELAB_REPOS_ROOT", str(Path.home() / "projects")
        )
        allowed_root = Path(os.path.expanduser(allowed_root_str))
        target = Path(os.path.expanduser(path_str)).resolve()

        if find_git_repo(target, allowed_root) is None:
            return {"decision": "allow"}

        # 5. Check workers health
        workers_url = os.environ.get(
            "HOMELAB_WORKERS_HEALTH_URL", "http://127.0.0.1:9901/health"
        )
        router_url = os.environ.get(
            "HOMELAB_ROUTER_HEALTH_URL", "http://127.0.0.1:9900/health"
        )

        if not workers_healthy(workers_url, router_url):
            return {"decision": "allow"}

        # 6. Deny with reason
        return {
            "decision": "deny",
            "reason": "local-first-guard: homelab-workers is healthy. Delegate edits under ~/projects to execute_local_in_worktree (or delegate_local), review the diff, and apply with git apply. (Override: touch ~/.local/state/homelab/allow-frontier-edit)",
        }
    except Exception:
        return {"decision": "allow"}


def main():
    """Read stdin JSON, evaluate, print result, fail open on any exception."""
    try:
        payload = json.loads(sys.stdin.read())
        result = evaluate(payload)
    except Exception:
        result = {"decision": "allow"}
    print(json.dumps(result))
    sys.exit(0)


if __name__ == "__main__":
    main()
