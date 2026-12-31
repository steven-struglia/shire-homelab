#!/usr/bin/env python3
"""Sync declarative slash-command skills from configs/open-webui/prompts.json
into a running Open WebUI instance (idempotent create/update).

Usage:
  OPEN_WEBUI_TOKEN=<api-key-or-jwt> ./scripts/open-webui/sync_open_webui_prompts.py
  # or interactive admin login:
  ./scripts/open-webui/sync_open_webui_prompts.py
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PROMPTS = REPO / "configs" / "open-webui" / "prompts.json"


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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("OPEN_WEBUI_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    args = ap.parse_args()

    items = json.loads(args.prompts.read_text(encoding="utf-8"))
    token = get_token(args.url)

    st, existing = api(args.url, "/api/v1/prompts/", token=token)
    existing_by_cmd = {}
    if st == 200 and isinstance(existing, list):
        for p in existing:
            cmd = (p.get("command") or "").lstrip("/")
            existing_by_cmd[cmd] = p

    for item in items:
        cmd = item["command"].lstrip("/")
        payload = {
            "command": cmd,
            "name": item["name"],
            "content": item["content"],
            "tags": item.get("tags", []),
            "access_grants": [
                {"principal_type": "user", "principal_id": "*", "permission": "read"}
            ],
            "is_production": True,
        }
        if cmd in existing_by_cmd:
            pid = existing_by_cmd[cmd]["id"]
            st, resp = api(args.url, f"/api/v1/prompts/id/{pid}/update", token=token, payload=payload)
            action = "updated"
        else:
            st, resp = api(args.url, "/api/v1/prompts/create", token=token, payload=payload)
            action = "created"
        if st != 200:
            print(f"FAIL {action} /{cmd} (HTTP {st}): {resp}", file=sys.stderr)
            return 1
        print(f"OK   {action:7s} /{cmd:18s} ({item['name']})")

    print("Done. Type '/' in any Open WebUI chat to use your synced skills.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
