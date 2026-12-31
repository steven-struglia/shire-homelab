#!/usr/bin/env python3
"""Streamable HTTP MCP server for headless Playwright browsing (JS-rendered pages).

Designed for text-only local models: returns clean rendered visible text,
page title, and labeled links (without blowing up context windows with raw HTML).

Tools exposed via MCP (POST /mcp):
  - browse_read       : render JS page in headless Chromium, return clean text + top links
  - browse_screenshot : render page and save a PNG screenshot to ~/.local/state/homelab/screenshots/

Usage:
  ~/.local/share/homelab-tools/venv/bin/python gateway/playwright_mcp.py --port 9903
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "homelab-browser", "version": "0.1.0"}
SHOTS_DIR = Path(os.environ.get("HOMELAB_SCREENSHOTS_DIR", str(Path.home() / ".local" / "state" / "homelab" / "screenshots")))

TOOLS = [
    {
        "name": "browse_read",
        "description": "Open a URL in headless Chromium (executes JavaScript), extract the clean rendered text and top links. Use when standard web fetch misses JS-rendered content.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "HTTP/HTTPS URL to render and read."},
                "wait_ms": {"type": "integer", "description": "Extra wait after load in ms (default 1200).", "default": 1200},
                "max_chars": {"type": "integer", "description": "Max text characters returned (default 10000).", "default": 10000},
            },
            "required": ["url"],
        },
    },
    {
        "name": "browse_screenshot",
        "description": "Open a URL in headless Chromium and save a PNG screenshot to disk, returning the file path.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "HTTP/HTTPS URL to capture."},
                "full_page": {"type": "boolean", "description": "Capture full scrollable page (default false).", "default": False},
            },
            "required": ["url"],
        },
    },
]


def _validate_url(url: str):
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ValueError("URL must start with http:// or https://")


def execute_tool(name: str, args: dict) -> dict:
    url = args.get("url", "").strip()
    _validate_url(url)
    t0 = time.perf_counter()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(int(args.get("wait_ms", 1200)))

            if name == "browse_read":
                max_chars = int(args.get("max_chars", 10000))
                title = page.title()
                text = page.evaluate(
                    """() => {
                        const clone = document.body.cloneNode(true);
                        clone.querySelectorAll('script,style,noscript,svg').forEach(e => e.remove());
                        return (clone.innerText || '').replace(/\\n{3,}/g, '\\n\\n').trim();
                    }"""
                )
                links = page.evaluate(
                    """() => Array.from(document.querySelectorAll('a[href]'))
                        .map(a => ({text: (a.innerText || '').trim().slice(0, 80), href: a.href}))
                        .filter(x => x.text && x.href.startsWith('http'))
                        .slice(0, 25)"""
                )
                return {
                    "url": page.url,
                    "title": title,
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "text": text[:max_chars],
                    "truncated": len(text) > max_chars,
                    "links": links,
                }

            if name == "browse_screenshot":
                SHOTS_DIR.mkdir(parents=True, exist_ok=True)
                out_path = str(SHOTS_DIR / f"shot_{int(time.time()*1000)}.png")
                page.screenshot(path=out_path, full_page=bool(args.get("full_page", False)))
                return {
                    "url": page.url,
                    "title": page.title(),
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "screenshot_path": out_path,
                }
        finally:
            browser.close()

    raise ValueError(f"Unknown tool: {name}")


class McpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args):
        sys.stderr.write(f"[playwright-mcp] {self.address_string()} - {fmt % args}\n")

    def send_json(self, code: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok", "tools": [t["name"] for t in TOOLS]})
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
    ap.add_argument("--port", type=int, default=9903)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), McpHandler)
    print(f"homelab-browser-mcp listening on http://{args.host}:{args.port}/mcp", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
