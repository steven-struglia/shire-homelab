#!/usr/bin/env python3
"""Sync Open WebUI core connections (homelab-router OpenAI URL, Local Workers MCP,
and Whisper STT) via Open WebUI's Admin REST API.

Safe on existing instances: merges MCP connectors by URL so existing Notion
OAuth 2.1 client registration metadata is preserved untouched.

Usage:
  OPEN_WEBUI_TOKEN=<api-key-or-jwt> ./scripts/open-webui/sync_open_webui_config.py
  # or interactive admin login:
  ./scripts/open-webui/sync_open_webui_config.py
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request


def api(url: str, path: str, token: str | None = None, payload: dict | None = None, method: str | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{url.rstrip('/')}{path}",
        data=data,
        headers=headers,
        method=method or ("POST" if data is not None else "GET"),
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def get_token(url: str) -> str:
    tok = os.environ.get("OPEN_WEBUI_TOKEN", "").strip()
    if tok:
        return tok
    email = os.environ.get("OPEN_WEBUI_EMAIL") or input("Open WebUI Admin email: ").strip()
    password = os.environ.get("OPEN_WEBUI_PASSWORD") or getpass.getpass("Open WebUI Admin password: ")
    status, data = api(url, "/api/v1/auths/signin", payload={"email": email, "password": password})
    if status != 200 or not isinstance(data, dict) or "token" not in data:
        sys.exit(f"Sign-in failed (HTTP {status}): {data}")
    return data["token"]


def sync_openai(url: str, token: str, router_url: str, router_key: str, keep_direct: bool):
    st, cur = api(url, "/openai/config", token=token)
    if st != 200 or not isinstance(cur, dict):
        sys.exit(f"GET /openai/config failed (HTTP {st}): {cur}")

    urls = list(cur.get("OPENAI_API_BASE_URLS") or [])
    keys = list(cur.get("OPENAI_API_KEYS") or [])
    configs = dict(cur.get("OPENAI_API_CONFIGS") or {})

    if keep_direct:
        if router_url not in urls:
            urls.insert(0, router_url)
            keys.insert(0, router_key)
            # shift index-keyed configs by +1
            configs = {str(int(k) + 1): v for k, v in configs.items() if k.isdigit()}
            configs["0"] = {"enable": True}
    else:
        urls = [router_url]
        keys = [router_key]
        configs = {"0": {"enable": True}}

    payload = {
        "ENABLE_OPENAI_API": True,
        "OPENAI_API_BASE_URLS": urls,
        "OPENAI_API_KEYS": keys,
        "OPENAI_API_CONFIGS": configs,
    }
    st, resp = api(url, "/openai/config/update", token=token, payload=payload)
    if st != 200:
        sys.exit(f"POST /openai/config/update failed (HTTP {st}): {resp}")
    print(f"OK   openai     -> {urls}")


def sync_mcp(url: str, token: str, workers_mcp_url: str, data_mcp_url: str, browser_mcp_url: str, worktree_mcp_url: str):
    st, cur = api(url, "/api/v1/configs/connectors", token=token)
    if st != 200 or not isinstance(cur, dict):
        sys.exit(f"GET /api/v1/configs/connectors failed (HTTP {st}): {cur}")

    conns = list(cur.get("TOOL_SERVER_CONNECTIONS") or [])
    by_url = {c.get("url"): i for i, c in enumerate(conns)}

    desired = [
        {
            "url": workers_mcp_url,
            "path": "",
            "type": "mcp",
            "auth_type": "none",
            "key": "",
            "config": {"enable": True},
            "info": {
                "id": "homelab-workers",
                "name": "Homelab Local Workers",
                "description": "Delegate bounded subtasks to local homelab models via homelab-router",
            },
        },
        {
            "url": data_mcp_url,
            "path": "",
            "type": "mcp",
            "auth_type": "none",
            "key": "",
            "config": {"enable": True},
            "info": {
                "id": "homelab-data-analyst",
                "name": "Homelab Data Analyst",
                "description": "Deterministic pandas/numpy/matplotlib CSV & Excel analytics",
            },
        },
        {
            "url": browser_mcp_url,
            "path": "",
            "type": "mcp",
            "auth_type": "none",
            "key": "",
            "config": {"enable": True},
            "info": {
                "id": "homelab-browser",
                "name": "Homelab Browser (Playwright)",
                "description": "Headless Chromium rendering for JS-heavy websites",
            },
        },
        {
            "url": worktree_mcp_url,
            "path": "",
            "type": "mcp",
            "auth_type": "none",
            "key": "",
            "config": {"enable": True},
            "info": {
                "id": "homelab-worktree",
                "name": "Homelab Git Worktree (Codex)",
                "description": "Isolated git worktrees, test runner, and diff inspection",
            },
        },
    ]
    for entry in desired:
        u = entry["url"]
        if u in by_url:
            conns[by_url[u]] = {**conns[by_url[u]], **entry}
        else:
            conns.append(entry)

    st, resp = api(url, "/api/v1/configs/connectors", token=token, payload={"TOOL_SERVER_CONNECTIONS": conns})
    if st != 200:
        sys.exit(f"POST /api/v1/configs/connectors failed (HTTP {st}): {resp}")
    ids = [(c.get("info") or {}).get("id") or c.get("url") for c in conns]
    print(f"OK   mcp        -> synced (active connectors: {ids})")


def sync_audio_stt(url: str, token: str, whisper_url: str, whisper_model: str):
    st, cur = api(url, "/api/v1/audio/config", token=token)
    if st != 200 or not isinstance(cur, dict):
        sys.exit(f"GET /api/v1/audio/config failed (HTTP {st}): {cur}")

    stt = dict(cur.get("stt") or {})
    stt["ENGINE"] = "openai"
    stt["OPENAI_API_BASE_URL"] = whisper_url
    stt["OPENAI_API_KEY"] = "local-whisper"
    stt["MODEL"] = whisper_model

    payload = {"tts": cur.get("tts") or {}, "stt": stt}
    if cur.get("realtime") is not None:
        payload["realtime"] = cur["realtime"]

    st, resp = api(url, "/api/v1/audio/config/update", token=token, payload=payload)
    if st != 200:
        sys.exit(f"POST /api/v1/audio/config/update failed (HTTP {st}): {resp}")
    print(f"OK   audio.stt  -> openai ({whisper_url}, model={whisper_model})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("OPEN_WEBUI_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--router-url", default=os.environ.get("HOMELAB_ROUTER_V1_URL", "http://127.0.0.1:9900/v1"))
    ap.add_argument("--router-key", default=os.environ.get("HOMELAB_ROUTER_KEY", "homelab-router"))
    ap.add_argument("--workers-mcp-url", default=os.environ.get("HOMELAB_WORKERS_MCP_URL", "http://127.0.0.1:9901/mcp"))
    ap.add_argument("--data-mcp-url", default=os.environ.get("HOMELAB_DATA_MCP_URL", "http://127.0.0.1:9902/mcp"))
    ap.add_argument("--browser-mcp-url", default=os.environ.get("HOMELAB_BROWSER_MCP_URL", "http://127.0.0.1:9903/mcp"))
    ap.add_argument("--worktree-mcp-url", default=os.environ.get("HOMELAB_WORKTREE_MCP_URL", "http://127.0.0.1:9904/mcp"))
    ap.add_argument("--whisper-url", default=os.environ.get("HOMELAB_WHISPER_URL", "http://127.0.0.1:8002/v1"))
    ap.add_argument("--whisper-model", default=os.environ.get("WHISPER_MODEL", "large-v3-turbo"))
    ap.add_argument("--replace-openai", action="store_true", help="Replace existing OpenAI URLs instead of prepending router")
    args = ap.parse_args()

    token = get_token(args.url)
    sync_openai(args.url, token, args.router_url, args.router_key, keep_direct=not args.replace_openai)
    sync_mcp(args.url, token, args.workers_mcp_url, args.data_mcp_url, args.browser_mcp_url, args.worktree_mcp_url)
    sync_audio_stt(args.url, token, args.whisper_url, args.whisper_model)
    print("Done. Refresh Open WebUI to pick up router models, homelab-workers MCP, and Whisper STT.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
