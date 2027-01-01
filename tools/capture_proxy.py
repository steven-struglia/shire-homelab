#!/usr/bin/env python3
"""Transparent logging proxy between Pi and the llama.cpp router (stdlib only).

Listens on 127.0.0.1:9931 (where Pi already points) and forwards every request
unchanged to the router moved to 127.0.0.1:9930 (override: LISTEN_PORT/UPSTREAM_PORT),
streams responses (including SSE) back, and saves each POST body to disk so we
can see exactly what the harness sends. The Authorization header is forwarded
but never written to disk.

Usage: tools/capture_proxy.py <capture_dir>
"""
import http.client
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LISTEN = ("127.0.0.1", int(os.environ.get("LISTEN_PORT", 9931)))
UPSTREAM = ("127.0.0.1", int(os.environ.get("UPSTREAM_PORT", 9930)))
HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "host", "content-length"}


class Proxy(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    counter = 0

    def _forward(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None

        if body and self.command == "POST":
            Proxy.counter += 1
            name = f"{Proxy.counter:03d}_{self.path.strip('/').replace('/', '_')}.json"
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                payload = {"_raw": body.decode("utf-8", "replace")}
            record = {"time": time.time(), "method": self.command, "path": self.path, "body": payload}
            (CAPTURE_DIR / name).write_text(json.dumps(record, indent=2))
            print(f"captured {name} ({len(body)} bytes)", flush=True)

        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        conn = http.client.HTTPConnection(*UPSTREAM, timeout=600)
        conn.request(self.command, self.path, body=body, headers=headers)
        resp = conn.getresponse()

        self.send_response(resp.status, resp.reason)
        for k, v in resp.getheaders():
            if k.lower() not in HOP_BY_HOP:
                self.send_header(k, v)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        # Stream in chunks so SSE tokens reach Pi as they are generated.
        while chunk := resp.read1(65536):
            self.wfile.write(f"{len(chunk):X}\r\n".encode() + chunk + b"\r\n")
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")
        conn.close()
        self.close_connection = True

    do_GET = do_POST = do_DELETE = do_PUT = _forward

    def log_message(self, fmt, *args):
        pass  # keep stdout for capture notices only


if __name__ == "__main__":
    CAPTURE_DIR = Path(sys.argv[1])
    CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
    print(f"proxy {LISTEN[0]}:{LISTEN[1]} -> {UPSTREAM[0]}:{UPSTREAM[1]}, saving to {CAPTURE_DIR}", flush=True)
    ThreadingHTTPServer(LISTEN, Proxy).serve_forever()
