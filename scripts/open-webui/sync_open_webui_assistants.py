#!/usr/bin/env python3
"""Sync declarative assistant presets from configs/open-webui/assistants.json
into a running Open WebUI instance via its REST API (idempotent create/update).

Usage:
  OPEN_WEBUI_TOKEN=<api-key-or-jwt> ./scripts/open-webui/sync_open_webui_assistants.py
  # or interactive admin login (prompts for email/password if OPEN_WEBUI_TOKEN is unset):
  ./scripts/open-webui/sync_open_webui_assistants.py --base-model qwen4-local

Overrides:
  --url         Open WebUI base URL (default: http://127.0.0.1:8080)
  --base-model  Underlying model ID (default: qwen4-local)
  --presets     Path to presets JSON (default: configs/open-webui/assistants.json)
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
DEFAULT_PRESETS = REPO / "configs" / "open-webui" / "assistants.json"


def api(url: str, path: str, token: str | None = None, payload: dict | None = None, method: str | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(f"{url.rstrip('/')}{path}", data=data, headers=headers, method=method or ("POST" if data else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        return e.code, err_body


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


def build_model_payload(preset: dict, base_model: str) -> dict:
    # Open WebUI maps MCP tool server IDs as "server:mcp:<id>" in meta.toolIds
    tool_ids = [f"server:mcp:{sid}" for sid in preset.get("tool_server_ids", [])]
    return {
        "id": preset["id"],
        "base_model_id": base_model,
        "name": preset["name"],
        "meta": {
            "description": preset.get("description", ""),
            "capabilities": preset.get("capabilities", {}),
            "defaultFeatureIds": preset.get("default_feature_ids", []),
            "builtinTools": preset.get("builtin_tools", {}),
            "toolIds": tool_ids,
        },
        "params": {
            "system": preset["system_prompt"],
        },
        "access_grants": [
            {"principal_type": "user", "principal_id": "*", "permission": "read"}
        ],
        "is_active": True,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("OPEN_WEBUI_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--base-model", default=os.environ.get("OPEN_WEBUI_BASE_MODEL"),
                    help="Optional override for all assistants (default: each preset's base_model role)")
    ap.add_argument("--presets", type=Path, default=DEFAULT_PRESETS)
    args = ap.parse_args()

    presets = json.loads(args.presets.read_text())
    token = get_token(args.url)

    status, existing = api(args.url, "/api/v1/models/all", token=token)
    if status != 200 or not isinstance(existing, list):
        status, existing = api(args.url, "/api/v1/models", token=token)
    existing_ids = {m["id"] for m in existing} if isinstance(existing, list) else set()

    for preset in presets:
        target_model = args.base_model or preset.get("base_model", "homelab/general")
        payload = build_model_payload(preset, target_model)
        mid = payload["id"]
        if mid in existing_ids:
            st, resp = api(args.url, "/api/v1/models/model/update", token=token, payload=payload)
            action = "updated"
        else:
            st, resp = api(args.url, "/api/v1/models/create", token=token, payload=payload)
            action = "created"
        if st != 200:
            print(f"FAIL {action} {mid} (HTTP {st}): {resp}", file=sys.stderr)
            return 1
        print(f"OK   {action:7s} {mid:18s} -> base={target_model}")

    print("Done. Assistants are now available in the Open WebUI model picker.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
