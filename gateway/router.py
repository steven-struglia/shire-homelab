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
import hashlib
import http.client
import json
import os
import re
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

# Thread-sticky cache: first-user-message hash -> (chosen_role, timestamp)
_THREAD_CACHE: dict[str, tuple[str, float]] = {}
_THREAD_TTL_S = 3600.0

# Circuit breaker: backend_name -> monotonic timestamp until which backend is skipped
_CIRCUIT_OPEN_UNTIL: dict[str, float] = {}

_REVIEW_RE = re.compile(
    r"(```|diff --git|\b(code review|review this|critique|audit|bug|refactor|traceback|stack trace|backtest|leakage|sharpe)\b)",
    re.I,
)
_CREATIVE_RE = re.compile(
    r"\b(instagram|reel|reels|carousel|caption|hook|hooks|content calendar|script|copywriting|marketing|campaign|brainstorm|post ideas|headline|tagline)\b",
    re.I,
)
_GENERAL_RE = re.compile(
    r"\b(notion|client|check-?in|coaching plan|summarize|summary|analyze|analysis|spreadsheet|csv|schedule|report|plan)\b",
    re.I,
)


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


def _extract_text(msg: dict) -> str:
    content = msg.get("content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def _thread_key(messages: list[dict]) -> str | None:
    for m in messages:
        if m.get("role") == "user":
            txt = _extract_text(m).strip()
            if txt:
                return hashlib.sha256(txt[:512].encode("utf-8")).hexdigest()[:16]
    return None


def classify_auto_role(cfg: dict, payload: dict) -> tuple[str, str]:
    """Tier-1 deterministic rules + thread stickiness + optional Tier-2 LLM hook.
    Returns (chosen_role, reason)."""
    auto = cfg.get("auto", {})
    default_role = auto.get("default_role", "homelab/fast")
    tool_role = auto.get("tool_call_role", "homelab/general")
    messages = payload.get("messages") or []

    # 1. Tools attached (e.g. Notion MCP) -> strongest tool-calling model
    if payload.get("tools"):
        return tool_role, "tools_present"

    # 2. Thread stickiness on follow-up turns (preserves KV-cache prefix reuse)
    user_msgs = [m for m in messages if m.get("role") == "user"]
    tkey = _thread_key(messages)
    now = time.time()
    if len(user_msgs) > 1 and tkey and tkey in _THREAD_CACHE:
        cached_role, ts = _THREAD_CACHE[tkey]
        if now - ts < _THREAD_TTL_S:
            return cached_role, "thread_sticky"

    latest = _extract_text(user_msgs[-1]) if user_msgs else ""
    total_chars = sum(len(_extract_text(m)) for m in messages)

    # 3. Tier-1 deterministic domain rules (<1 ms)
    if _REVIEW_RE.search(latest):
        role, reason = "homelab/review", "rule:review"
    elif _CREATIVE_RE.search(latest):
        role, reason = "homelab/creative", "rule:creative"
    elif _GENERAL_RE.search(latest) or total_chars > 12000:
        role, reason = "homelab/general", "rule:general"
    elif auto.get("mode") == "llm":
        role, reason = _classify_via_llm(cfg, latest, default_role)
    else:
        role, reason = default_role, "rule:default"

    if tkey:
        _THREAD_CACHE[tkey] = (role, now)
    return role, reason


def _classify_via_llm(cfg: dict, prompt: str, fallback_role: str) -> tuple[str, str]:
    """Tier-2 fast LLM classifier hook (works with Arch-Router-1.5B or any fast /v1 model)."""
    auto = cfg.get("auto", {})
    clf_role = auto.get("classifier_role", "homelab/fast")
    targets = resolve_targets(cfg, clf_role)
    if not targets:
        return fallback_role, "llm:no_target"
    bname, bcfg, upstream_model = targets[0]
    valid_roles = [r for r in cfg.get("roles", {}).keys() if r != auto.get("role_id")]
    clf_body = json.dumps(
        {
            "model": upstream_model,
            "temperature": 0.0,
            "max_tokens": 24,
            "messages": [
                {
                    "role": "system",
                    "content": f"Classify the user prompt into exactly one role from {valid_roles}. Reply with ONLY the role string.",
                },
                {"role": "user", "content": prompt[:1000]},
            ],
        }
    ).encode("utf-8")
    conn = None
    try:
        conn, resp = open_upstream(bcfg["base_url"], "/chat/completions", "POST", clf_body, backend_api_key(bcfg), 10.0)
        data = json.loads(resp.read().decode("utf-8"))
        conn.close()
        text = (data["choices"][0]["message"].get("content") or "").strip()
        for r in valid_roles:
            if r in text:
                return r, f"llm:{bname}"
    except Exception:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return fallback_role, "llm:fallback"


def is_circuit_open(backend_name: str) -> bool:
    return time.monotonic() < _CIRCUIT_OPEN_UNTIL.get(backend_name, 0.0)


def trip_circuit(backend_name: str, cooldown_s: float):
    _CIRCUIT_OPEN_UNTIL[backend_name] = time.monotonic() + cooldown_s


def reset_circuit(backend_name: str):
    _CIRCUIT_OPEN_UNTIL.pop(backend_name, None)


def log_telemetry(cfg: dict, record: dict):
    """Append metadata-only routing telemetry (never logs prompt content)."""
    path_str = cfg.get("server", {}).get("telemetry_log", "")
    if not path_str:
        return
    try:
        p = Path(os.path.expanduser(path_str))
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass


def resolve_targets(cfg: dict, requested_model: str) -> list[tuple[str, dict, str]]:
    """Return ordered list of (backend_name, backend_cfg, upstream_model),
    enforcing per-role privacy='local_only' against cloud backends."""
    roles = cfg.get("roles", {})
    backends = cfg.get("backends", {})
    if requested_model in roles:
        role = roles[requested_model]
        role_privacy = role.get("privacy", "local_only")
        entries = [role["primary"], *role.get("fallbacks", [])]
        out = []
        for entry in entries:
            bname = entry["backend"]
            if bname in backends:
                bcfg = backends[bname]
                if role_privacy == "local_only" and bcfg.get("privacy", "local") != "local":
                    continue
                out.append((bname, bcfg, entry["model"]))
        return out
    return []


def open_upstream(
    base_url: str,
    sub_path: str,
    method: str,
    body: bytes | None,
    api_key: str,
    read_timeout: float,
    connect_timeout: float = 2.0,
):
    parsed = urllib.parse.urlsplit(base_url.rstrip("/") + sub_path)
    conn_cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(parsed.hostname, parsed.port, timeout=connect_timeout)
    conn.connect()
    if conn.sock is not None:
        conn.sock.settimeout(read_timeout)
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "*/*"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(body))
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    return conn, resp


def make_handler(cfg: dict):
    srv_cfg = cfg.get("server", {})
    read_timeout = float(srv_cfg.get("timeout_seconds", 180))
    connect_timeout = float(srv_cfg.get("connect_timeout_seconds", 2.0))
    cb_seconds = float(srv_cfg.get("circuit_breaker_seconds", 30.0))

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
                        "privacy": b.get("privacy", "local"),
                        "circuit_open": is_circuit_open(name),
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
                auto = cfg.get("auto", {})
                if auto.get("enabled"):
                    models.append(
                        {
                            "id": auto.get("role_id", "homelab/auto"),
                            "object": "model",
                            "created": now,
                            "owned_by": "homelab-router",
                            "description": auto.get("description", "Automatic task router"),
                            "mode": auto.get("mode", "rules"),
                        }
                    )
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
            routed_role = requested_model
            route_reason = "explicit"
            auto = cfg.get("auto", {})
            is_auto = bool(auto.get("enabled")) and requested_model == auto.get("role_id", "homelab/auto")
            if is_auto:
                routed_role, route_reason = classify_auto_role(cfg, payload)

            targets = resolve_targets(cfg, routed_role)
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
            t_req = time.perf_counter()
            for bname, bcfg, upstream_model in targets:
                if is_circuit_open(bname):
                    last_err = f"{bname}: circuit open"
                    continue
                fwd = dict(payload)
                fwd["model"] = upstream_model
                fwd_bytes = json.dumps(fwd).encode("utf-8")
                conn = None
                try:
                    conn, resp = open_upstream(
                        bcfg["base_url"],
                        sub_path,
                        "POST",
                        fwd_bytes,
                        backend_api_key(bcfg),
                        read_timeout=read_timeout,
                        connect_timeout=connect_timeout,
                    )
                    if resp.status >= 500:
                        last_err = f"{bname} HTTP {resp.status}: {resp.read(512).decode('utf-8', 'replace')}"
                        trip_circuit(bname, cb_seconds)
                        conn.close()
                        continue
                    reset_circuit(bname)

                    ctype = resp.getheader("Content-Type", "application/json")
                    is_stream = bool(payload.get("stream")) or "text/event-stream" in ctype

                    self.send_response(resp.status)
                    self.send_header("Content-Type", ctype)
                    self.send_header("X-Homelab-Backend", bname)
                    self.send_header("X-Homelab-Upstream-Model", upstream_model)
                    self.send_header("X-Homelab-Routed-Role", routed_role)
                    self.send_header("X-Homelab-Route-Reason", route_reason)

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
                    rec = {
                        "ts": int(time.time()),
                        "requested": requested_model,
                        "routed_role": routed_role,
                        "reason": route_reason,
                        "backend": bname,
                        "upstream_model": upstream_model,
                        "stream": is_stream,
                        "status": resp.status,
                        "elapsed_ms": round((time.perf_counter() - t_req) * 1000, 1),
                    }
                    if is_auto:
                        rec["peer"] = {
                            "addr": self.client_address[0],
                            "user_agent": (self.headers.get("User-Agent") or "")[:120],
                            "forwarded_for": self.headers.get("X-Forwarded-For"),
                        }
                    log_telemetry(cfg, rec)
                    return
                except Exception as e:
                    last_err = f"{bname} ({bcfg['base_url']}): {e}"
                    trip_circuit(bname, cb_seconds)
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
