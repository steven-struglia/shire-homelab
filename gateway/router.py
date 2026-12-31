#!/usr/bin/env python3
"""Zero-dependency OpenAI-compatible role router for heterogeneous homelab nodes.

Reads configs/router/routes.toml (Python 3.12+ stdlib tomllib), exposes logical
task roles via GET /v1/models, and proxies /v1/chat/completions (including SSE
streaming and tool calls) to whichever engine backs each role (CUDA llama.cpp,
macOS MLX / Splash, etc.) with ordered fallback.

Usage:
  ./gateway/router.py
  ./gateway/router.py --config configs/router/routes.toml --port 9900
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO / "configs" / "router" / "routes.toml"


def load_config(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def backend_api_key(backend: dict) -> str:
    env_name = backend.get("api_key_env", "")
    if env_name and os.environ.get(env_name):
        return os.environ[env_name].strip()
    return "local"


def check_backend_health(backend: dict, timeout: float = 2.0) -> dict:
    url = backend.get("health_url") or f"{backend['base_url'].rstrip('/')}/models"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {backend_api_key(backend)}"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return {"ok": 200 <= resp.status < 300, "status": resp.status, "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}
    except Exception as e:
        return {"ok": False, "error": str(e), "latency_ms": round((time.perf_counter() - t0) * 1000, 1)}


def resolve_targets(cfg: dict, requested_model: str) -> list[tuple[str, dict, str]]:
    """Return ordered list of (backend_name, backend_cfg, upstream_model)."""
    roles = cfg.get("roles", {})
    backends = cfg.get("backends", {})
    if requested_model in roles:
        role = roles[requested_model]
        entries = [role["primary"], *role.get("fallbacks", [])]
        out = []
        for entry in entries:
            bname = entry["backend"]
            if bname in backends:
                out.append((bname, backends[bname], entry["model"]))
        return out
    return []


def open_upstream(base_url: str, sub_path: str, method: str, body: bytes | None, api_key: str, timeout: float):
    parsed = urllib.parse.urlsplit(base_url.rstrip("/") + sub_path)
    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parsed.hostname, parsed.port, timeout=timeout)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "*/*"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body))
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    return conn, resp


def make_handler(cfg: dict):
    timeout = float(cfg.get("server", {}).get("timeout_seconds", 180))

    class RouterHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args):
            sys.stderr.write(f"[router] {self.address_string()} - {fmt % args}\n")

        def send_json(self, code: int, obj: dict):
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/health":
                backends_status = {
                    name: {
                        "engine": b.get("engine"),
                        "node": b.get("node"),
                        "base_url": b.get("base_url"),
                        **check_backend_health(b),
                    }
                    for name, b in cfg.get("backends", {}).items()
                }
                self.send_json(200, {"status": "ok", "backends": backends_status, "roles": list(cfg.get("roles", {}).keys())})
                return

            if self.path in ("/v1/models", "/models"):
                now = int(time.time())
                models = []
                for role_id, rcfg in cfg.get("roles", {}).items():
                    models.append(
                        {
                            "id": role_id,
                            "object": "model",
                            "created": now,
                            "owned_by": "homelab-router",
                            "description": rcfg.get("description", ""),
                            "primary": rcfg.get("primary"),
                        }
                    )
                self.send_json(200, {"object": "list", "data": models})
                return

            self.send_json(404, {"error": {"message": f"Unknown route: {self.path}"}})

        def do_POST(self):
            if self.path not in ("/v1/chat/completions", "/v1/completions", "/v1/embeddings"):
                self.send_json(404, {"error": {"message": f"Unsupported endpoint: {self.path}"}})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw_body.decode("utf-8"))
            except Exception as e:
                self.send_json(400, {"error": {"message": f"Invalid JSON body: {e}"}})
                return

            requested_model = payload.get("model", "")
            targets = resolve_targets(cfg, requested_model)
            if not targets:
                self.send_json(
                    404,
                    {
                        "error": {
                            "message": f"Unknown role '{requested_model}'. Available: {list(cfg.get('roles', {}).keys())}"
                        }
                    },
                )
                return

            sub_path = self.path[3:] if self.path.startswith("/v1") else self.path
            last_err = None
            for bname, bcfg, upstream_model in targets:
                fwd = dict(payload)
                fwd["model"] = upstream_model
                fwd_bytes = json.dumps(fwd).encode("utf-8")
                conn = None
                try:
                    conn, resp = open_upstream(bcfg["base_url"], sub_path, "POST", fwd_bytes, backend_api_key(bcfg), timeout)
                    if resp.status >= 500:
                        last_err = f"{bname} HTTP {resp.status}: {resp.read(512).decode('utf-8', 'replace')}"
                        conn.close()
                        continue

                    ctype = resp.getheader("Content-Type", "application/json")
                    is_stream = bool(payload.get("stream")) or "text/event-stream" in ctype

                    self.send_response(resp.status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("X-Homelab-Backend", bname)
                    self.send_header("X-Homelab-Upstream-Model", upstream_model)

                    if is_stream:
                        self.send_header("Cache-Control", "no-cache")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        while True:
                            chunk = resp.read1(4096) if hasattr(resp, "read1") else resp.read(1024)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        self.close_connection = True
                    else:
                        data = resp.read()
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                    conn.close()
                    return
                except Exception as e:
                    last_err = f"{bname} ({bcfg['base_url']}): {e}"
                    if conn is not None:
                        try:
                            conn.close()
                        except Exception:
                            pass
                    continue

            self.send_json(502, {"error": {"message": f"All backends failed for '{requested_model}': {last_err}"}})

    return RouterHandler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    host = args.host or cfg.get("server", {}).get("host", "127.0.0.1")
    port = args.port or int(cfg.get("server", {}).get("port", 9900))

    server = ThreadingHTTPServer((host, port), make_handler(cfg))
    print(f"homelab-router listening on http://{host}:{port}/v1 (config={args.config})", flush=True)
    print(f"  roles: {', '.join(cfg.get('roles', {}).keys())}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down homelab-router.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
