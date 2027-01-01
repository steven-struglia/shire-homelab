import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

HOOKS_DIR = Path(__file__).resolve().parents[1] / "configs" / "antigravity" / "hooks"
sys.path.insert(0, str(HOOKS_DIR))
from local_first_guard import evaluate, find_git_repo, workers_healthy  # noqa: E402


def _make_handler(response_body, status=200):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps(response_body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):
            pass

    return Handler


class TestLocalFirstGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.bypass_file = os.path.join(self.root, "no-such-bypass")
        self.env_base = {
            "HOMELAB_REPOS_ROOT": self.root,
            "HOMELAB_WORKERS_HEALTH_URL": "http://127.0.0.1:1/health",
            "HOMELAB_ROUTER_HEALTH_URL": "http://127.0.0.1:1/health",
            "LOCAL_FIRST_GUARD_BYPASS_FILE": self.bypass_file,
            "LOCAL_FIRST_GUARD_BYPASS": "0",
        }
        self._servers = []

    def tearDown(self):
        for s in self._servers:
            s.shutdown()
            s.server_close()
        self._servers.clear()
        self.tmp.cleanup()

    def _start_server(self, body, status=200):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(body, status))
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self._servers.append(srv)
        return f"http://127.0.0.1:{srv.server_port}/health"

    def _make_git_repo(self, name="repo"):
        repo = os.path.join(self.root, name)
        os.makedirs(os.path.join(repo, ".git"), exist_ok=True)
        return repo

    def _payload(self, name, path):
        return {"toolCall": {"name": name, "args": {"Path": path}}}

    def test_allows_non_edit_tool(self):
        with patch.dict(os.environ, self.env_base, clear=False):
            result = evaluate(self._payload("read_file", "/tmp/x.txt"))
            self.assertEqual(result["decision"], "allow")

    def test_allows_edit_outside_repos_root(self):
        with patch.dict(os.environ, self.env_base, clear=False):
            result = evaluate(self._payload("edit_file", "/tmp/foo.txt"))
            self.assertEqual(result["decision"], "allow")

    def test_allows_edit_inside_root_no_git(self):
        plain = os.path.join(self.root, "plain")
        os.makedirs(plain, exist_ok=True)
        w_url = self._start_server({"status": "ok"})
        r_url = self._start_server({"status": "ok", "backends": {"b": {"ok": True, "circuit_open": False}}})
        env = {**self.env_base, "HOMELAB_WORKERS_HEALTH_URL": w_url, "HOMELAB_ROUTER_HEALTH_URL": r_url}
        with patch.dict(os.environ, env, clear=False):
            result = evaluate(self._payload("edit_file", os.path.join(plain, "f.txt")))
            self.assertEqual(result["decision"], "allow")

    def test_denies_edit_and_write_in_git_repo_when_healthy(self):
        repo = self._make_git_repo()
        w_url = self._start_server({"status": "ok"})
        r_url = self._start_server({"status": "ok", "backends": {"b": {"ok": True, "circuit_open": False}}})
        env = {**self.env_base, "HOMELAB_WORKERS_HEALTH_URL": w_url, "HOMELAB_ROUTER_HEALTH_URL": r_url}
        with patch.dict(os.environ, env, clear=False):
            for tool in ("edit_file", "write_file"):
                result = evaluate(self._payload(tool, os.path.join(repo, "src.py")))
                self.assertEqual(result["decision"], "deny", f"{tool} should be denied")
                self.assertIn("execute_local_in_worktree", result.get("reason", ""))
                self.assertNotIn("allow-frontier-edit", result.get("reason", ""))
                self.assertNotIn("Override", result.get("reason", ""))

    def test_fails_open_on_circuit_open(self):
        repo = self._make_git_repo()
        w_url = self._start_server({"status": "ok"})
        r_url = self._start_server({"status": "ok", "backends": {"b": {"ok": True, "circuit_open": True}}})
        env = {**self.env_base, "HOMELAB_WORKERS_HEALTH_URL": w_url, "HOMELAB_ROUTER_HEALTH_URL": r_url}
        with patch.dict(os.environ, env, clear=False):
            result = evaluate(self._payload("edit_file", os.path.join(repo, "src.py")))
            self.assertEqual(result["decision"], "allow")

    def test_fails_open_when_health_unreachable(self):
        repo = self._make_git_repo()
        with patch.dict(os.environ, self.env_base, clear=False):
            result = evaluate(self._payload("edit_file", os.path.join(repo, "src.py")))
            self.assertEqual(result["decision"], "allow")

    def test_allows_when_bypass_file_exists(self):
        repo = self._make_git_repo()
        w_url = self._start_server({"status": "ok"})
        r_url = self._start_server({"status": "ok", "backends": {"b": {"ok": True, "circuit_open": False}}})
        Path(self.bypass_file).write_text("1")
        env = {**self.env_base, "HOMELAB_WORKERS_HEALTH_URL": w_url, "HOMELAB_ROUTER_HEALTH_URL": r_url}
        with patch.dict(os.environ, env, clear=False):
            result = evaluate(self._payload("edit_file", os.path.join(repo, "src.py")))
            self.assertEqual(result["decision"], "allow")

    def test_allows_when_env_bypass_set(self):
        repo = self._make_git_repo()
        w_url = self._start_server({"status": "ok"})
        r_url = self._start_server({"status": "ok", "backends": {"b": {"ok": True, "circuit_open": False}}})
        env = {**self.env_base, "HOMELAB_WORKERS_HEALTH_URL": w_url, "HOMELAB_ROUTER_HEALTH_URL": r_url, "LOCAL_FIRST_GUARD_BYPASS": "1"}
        with patch.dict(os.environ, env, clear=False):
            result = evaluate(self._payload("edit_file", os.path.join(repo, "src.py")))
            self.assertEqual(result["decision"], "allow")


if __name__ == "__main__":
    unittest.main()
