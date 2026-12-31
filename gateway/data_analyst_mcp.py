#!/usr/bin/env python3
"""Streamable HTTP MCP server for deterministic Python CSV/Excel analytics & charts.

Runs analysis in an isolated subprocess with a strict timeout so local LLMs
never do mental arithmetic on Manny's Instagram/client exports or quant CSVs.

Tools exposed via MCP (POST /mcp):
  - inspect_dataset : exact schema, row count, missing values, summary stats, head
  - run_analysis    : execute bounded pandas/numpy/matplotlib code, auto-save charts

Usage:
  ~/.local/share/homelab-tools/venv/bin/python gateway/data_analyst_mcp.py --port 9902
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PROTOCOL_VERSION = "2025-03-26"
SERVER_INFO = {"name": "homelab-data-analyst", "version": "0.1.0"}
CHARTS_DIR = Path(os.environ.get("HOMELAB_CHARTS_DIR", str(Path.home() / ".local" / "state" / "homelab" / "charts")))

TOOLS = [
    {
        "name": "inspect_dataset",
        "description": "Load a CSV, Excel (.xlsx/.xls), Parquet, or JSON file and return exact shape, columns, dtypes, missing counts, numeric summary stats, and the first 5 rows.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or ~/ path to the dataset file."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "run_analysis",
        "description": "Run deterministic Python (pandas as pd, numpy as np, matplotlib.pyplot as plt) in a 20s subprocess. If data_path is provided, it is preloaded as `df`. Any matplotlib figure is auto-saved to disk and its path returned.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python code to run. Print exact results to stdout."},
                "data_path": {"type": "string", "description": "Optional path to CSV/Excel/Parquet/JSON file preloaded as `df`.", "default": ""},
            },
            "required": ["code"],
        },
    },
]

_LOADER_SNIPPET = """
import json, os, sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

def load_df(p: str) -> pd.DataFrame:
    fp = Path(os.path.expanduser(p))
    if not fp.exists():
        raise FileNotFoundError(f"File not found: {fp}")
    suf = fp.suffix.lower()
    if suf == ".csv": return pd.read_csv(fp)
    if suf in (".xlsx", ".xls"): return pd.read_excel(fp)
    if suf == ".parquet": return pd.read_parquet(fp)
    if suf == ".json": return pd.read_json(fp)
    return pd.read_csv(fp)
"""


def run_subproc(script: str, timeout: float = 20.0) -> dict:
    t0 = time.perf_counter()
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as tf:
        tf.write(script)
        tf_path = tf.name
    try:
        proc = subprocess.run(
            [sys.executable, tf_path],
            capture_output=True,
            text=True,
            timeout=timeout,
            env={**os.environ, "MPLBACKEND": "Agg"},
        )
        return {
            "exit_code": proc.returncode,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "stdout": proc.stdout[:12000],
            "stderr": proc.stderr[:4000],
        }
    finally:
        try:
            os.unlink(tf_path)
        except OSError:
            pass


def execute_tool(name: str, args: dict) -> dict:
    if name == "inspect_dataset":
        path = args["path"]
        script = _LOADER_SNIPPET + f"""
df = load_df({path!r})
info = {{
    "rows": int(len(df)),
    "cols": int(len(df.columns)),
    "columns": {{c: str(t) for c, t in df.dtypes.items()}},
    "missing": {{c: int(v) for c, v in df.isna().sum().items() if v > 0}},
    "numeric_summary": df.describe().round(4).to_dict() if len(df.select_dtypes("number").columns) else {{}},
    "head": df.head(5).astype(str).to_dict(orient="records"),
}}
print(json.dumps(info, indent=2))
"""
        res = run_subproc(script, timeout=20.0)
        if res["exit_code"] != 0:
            raise RuntimeError(res["stderr"] or res["stdout"])
        return json.loads(res["stdout"])

    if name == "run_analysis":
        CHARTS_DIR.mkdir(parents=True, exist_ok=True)
        chart_path = str(CHARTS_DIR / f"chart_{int(time.time()*1000)}.png")
        data_path = args.get("data_path") or ""
        user_code = args["code"]
        preload = f"df = load_df({data_path!r})\n" if data_path else ""
        script = _LOADER_SNIPPET + preload + user_code + f"""
if plt.get_fignums():
    plt.tight_layout()
    plt.savefig({chart_path!r}, dpi=140)
    print("\\n__CHART_SAVED__:" + {chart_path!r})
"""
        res = run_subproc(script, timeout=20.0)
        chart = None
        lines = []
        for line in res["stdout"].splitlines():
            if line.startswith("__CHART_SAVED__:"):
                chart = line.split(":", 1)[1].strip()
            else:
                lines.append(line)
        res["stdout"] = "\n".join(lines).strip()
        if chart:
            res["chart_path"] = chart
        return res

    raise ValueError(f"Unknown tool: {name}")


class McpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args):
        sys.stderr.write(f"[data-analyst-mcp] {self.address_string()} - {fmt % args}\n")

    def send_json(self, code: int, obj: dict):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"status": "ok", "tools": [t["name"] for t in TOOLS], "charts_dir": str(CHARTS_DIR)})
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
                content_blocks = [{"type": "text", "text": json.dumps(out, indent=2)}]
                chart_path = out.get("chart_path") if isinstance(out, dict) else None
                if chart_path and Path(chart_path).is_file():
                    b64 = base64.b64encode(Path(chart_path).read_bytes()).decode("ascii")
                    content_blocks.append({"type": "image", "data": b64, "mimeType": "image/png"})
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"content": content_blocks, "isError": False}})
            except Exception as e:
                self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}})
            return
        self.send_json(200, {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9902)
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), McpHandler)
    print(f"homelab-data-analyst-mcp listening on http://{args.host}:{args.port}/mcp", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
