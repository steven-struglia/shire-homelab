#!/usr/bin/env python3
"""Sync declarative Open WebUI Filter/Function plugins from
configs/open-webui/functions/*.py into a running Open WebUI instance,
enabling them globally (idempotent create/update).

Usage:
  OPEN_WEBUI_TOKEN=<api-key-or-jwt> ./scripts/open-webui/sync_open_webui_functions.py
  # or interactive admin login:
  ./scripts/open-webui/sync_open_webui_functions.py
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DIR = REPO / "configs" / "open-webui" / "functions"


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


def parse_frontmatter(source: str, fallback_name: str) -> tuple[str, str]:
    m = re.match(r'\s*"""(.*?)"""', source, re.S)
    title, desc = fallback_name, ""
    if m:
        for line in m.group(1).splitlines():
            if line.lower().startswith("title:"):
                title = line.split(":", 1)[1].strip()
            elif line.lower().startswith("description:"):
                desc = line.split(":", 1)[1].strip()
    return title, desc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("OPEN_WEBUI_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = ap.parse_args()

    files = sorted(args.dir.glob("*.py"))
    if not files:
        print(f"No .py functions found in {args.dir}")
        return 0

    token = get_token(args.url)
    st, existing = api(args.url, "/api/v1/functions/", token=token)
    existing_map = {f["id"]: f for f in existing} if (st == 200 and isinstance(existing, list)) else {}

    for path in files:
        fid = path.stem
        content = path.read_text(encoding="utf-8")
        name, desc = parse_frontmatter(content, fid)
        payload = {"id": fid, "name": name, "content": content, "meta": {"description": desc}}

        if fid in existing_map:
            st, resp = api(args.url, f"/api/v1/functions/id/{fid}/update", token=token, payload=payload)
            action = "updated"
        else:
            st, resp = api(args.url, "/api/v1/functions/create", token=token, payload=payload)
            action = "created"

        if st != 200 or not isinstance(resp, dict):
            print(f"FAIL {action} {fid} (HTTP {st}): {resp}", file=sys.stderr)
            return 1

        # Ensure active and global (idempotent)
        if not resp.get("is_active", False):
            api(args.url, f"/api/v1/functions/id/{fid}/toggle", token=token, method="POST")
        if not resp.get("is_global", False):
            api(args.url, f"/api/v1/functions/id/{fid}/toggle/global", token=token, method="POST")

        print(f"OK   {action:7s} {fid:20s} ({name}) [active + global]")

    print("Done. Refresh Open WebUI to see token/context usage below each response.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
