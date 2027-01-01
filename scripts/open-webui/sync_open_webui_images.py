#!/usr/bin/env python3
"""Sync declarative Open WebUI image generation connections (ComfyUI / Flux.1-schnell)
from configs/open-webui/images.json into Open WebUI (idempotent).

By default, updates Open WebUI's SQLite config table directly (reads in Open WebUI
0.14+ are direct DB lookups, so changes take effect immediately with no restart).
Pass --api to push through the REST API (/api/v1/images/config/update) instead.

Usage:
  ./scripts/open-webui/sync_open_webui_images.py
  ./scripts/open-webui/sync_open_webui_images.py --comfyui-url http://<rtx4080-ts-ip>:8188
  OPEN_WEBUI_TOKEN=<jwt-or-api-key> ./scripts/open-webui/sync_open_webui_images.py --api
"""
from __future__ import annotations

import argparse
import copy
import getpass
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO / "configs" / "open-webui" / "images.json"
DEFAULT_DB = Path(
    os.environ.get(
        "OPEN_WEBUI_DB",
        os.path.join(
            os.environ.get("DATA_DIR", os.path.expanduser("~/.local/share/homelab-open-webui/data")),
            "webui.db",
        ),
    )
)


def load_spec(config_path: Path, comfyui_url: str | None) -> dict:
    spec = json.loads(config_path.read_text(encoding="utf-8"))
    connections = []
    for raw in spec.get("connections", []):
        conn = copy.deepcopy(raw)
        cfg = conn.setdefault("config", {})
        if conn.get("type") == "comfyui" and comfyui_url:
            conn["url"] = comfyui_url.rstrip("/")
        else:
            conn["url"] = str(conn.get("url") or "").rstrip("/")

        workflow_file = cfg.pop("workflow_file", None)
        if workflow_file:
            wf_path = (REPO / workflow_file).resolve()
            if not wf_path.is_file():
                sys.exit(f"Workflow file not found: {wf_path}")
            # Validate JSON and keep formatted workflow text
            wf_text = wf_path.read_text(encoding="utf-8")
            json.loads(wf_text)
            cfg["workflow"] = wf_text

        edit_workflow_file = cfg.pop("edit_workflow_file", None)
        if edit_workflow_file:
            ewf_path = (REPO / edit_workflow_file).resolve()
            if not ewf_path.is_file():
                sys.exit(f"Edit workflow file not found: {ewf_path}")
            ewf_text = ewf_path.read_text(encoding="utf-8")
            json.loads(ewf_text)
            cfg["edit_workflow"] = ewf_text

        connections.append(conn)

    spec["connections"] = connections
    return spec


def merge_connections(existing: list[dict], declared: list[dict]) -> list[dict]:
    """Merge declared connections into existing ones without duplicating same id or (type, name)."""
    merged = [copy.deepcopy(c) for c in existing if isinstance(c, dict)]
    for target in declared:
        match_idx = next(
            (
                i
                for i, cur in enumerate(merged)
                if cur.get("id") == target.get("id")
                or (
                    cur.get("type") == target.get("type")
                    and cur.get("name") == target.get("name")
                )
            ),
            None,
        )
        if match_idx is not None:
            merged[match_idx] = copy.deepcopy(target)
        else:
            merged.append(copy.deepcopy(target))
    return merged


def apply_via_db(db_path: Path, spec: dict, dry_run: bool) -> int:
    if not db_path.is_file():
        sys.exit(f"Open WebUI database not found: {db_path}")

    con = sqlite3.connect(str(db_path), timeout=15)
    try:
        cur = con.cursor()
        cur.execute("SELECT value FROM config WHERE key = 'images.connections'")
        row = cur.fetchone()
        existing_conns = json.loads(row[0]) if (row and row[0]) else []
        merged_conns = merge_connections(existing_conns, spec["connections"])

        updates = {
            "image_generation.enable": bool(spec.get("enable_image_generation", True)),
            "image_generation.prompt.enable": bool(spec.get("enable_image_prompt_generation", True)),
            "images.edit.enable": bool(spec.get("enable_image_edit", False)),
            "image_generation.default_model": str(spec.get("default_model", "")),
            "images.edit.default_model": str(spec.get("edit_default_model", "")),
            "images.connections": merged_conns,
        }

        if dry_run:
            print(json.dumps(updates, indent=2))
            return 0

        now = int(time.time())
        with con:
            for key, value in updates.items():
                encoded = json.dumps(value)
                con.execute(
                    """
                    INSERT INTO config (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        updated_at = excluded.updated_at
                    """,
                    (key, encoded, now),
                )
    finally:
        con.close()

    for conn in spec["connections"]:
        cfg = conn.get("config", {})
        print(
            f"OK   synced {conn['id']} ({conn['type']} @ {conn['url']}) "
            f"models={cfg.get('model_ids')} size={cfg.get('size')} steps={cfg.get('steps')}"
        )
    print(f"OK   default_model = {spec.get('default_model')!r} (db={db_path})")
    return 0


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


def apply_via_api(url: str, spec: dict, dry_run: bool) -> int:
    token = get_token(url)
    st, current = api(url, "/api/v1/images/config", token=token)
    if st != 200 or not isinstance(current, dict):
        sys.exit(f"Failed to read current images config (HTTP {st}): {current}")

    merged_conns = merge_connections(current.get("IMAGE_CONNECTIONS") or [], spec["connections"])
    payload = {
        "ENABLE_IMAGE_GENERATION": bool(spec.get("enable_image_generation", True)),
        "ENABLE_IMAGE_PROMPT_GENERATION": bool(spec.get("enable_image_prompt_generation", True)),
        "ENABLE_IMAGE_EDIT": bool(spec.get("enable_image_edit", False)),
        "IMAGE_GENERATION_DEFAULT_MODEL": str(spec.get("default_model", "")),
        "IMAGE_EDIT_DEFAULT_MODEL": str(spec.get("edit_default_model", "")),
        "IMAGE_CONNECTIONS": merged_conns,
    }
    if dry_run:
        print(json.dumps(payload, indent=2))
        return 0

    st, resp = api(url, "/api/v1/images/config/update", token=token, payload=payload)
    if st != 200:
        sys.exit(f"Failed to update images config (HTTP {st}): {resp}")

    for conn in spec["connections"]:
        cfg = conn.get("config", {})
        print(
            f"OK   synced {conn['id']} ({conn['type']} @ {conn['url']}) "
            f"models={cfg.get('model_ids')} size={cfg.get('size')} steps={cfg.get('steps')}"
        )
    print(f"OK   default_model = {spec.get('default_model')!r} (api={url})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync Open WebUI image generation connections from IaC JSON.")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Declarative images JSON path")
    ap.add_argument("--comfyui-url", default=os.environ.get("COMFYUI_BASE_URL") or None,
                    help="Override ComfyUI URL (e.g. http://<rtx4080-ts-ip>:8188)")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB, help="Open WebUI SQLite DB path (default mode)")
    ap.add_argument("--api", action="store_true", help="Sync via Open WebUI REST API instead of SQLite")
    ap.add_argument("--url", default=os.environ.get("OPEN_WEBUI_URL", "http://127.0.0.1:8080"),
                    help="Open WebUI base URL when using --api")
    ap.add_argument("--dry-run", action="store_true", help="Print resulting config without writing")
    args = ap.parse_args()

    spec = load_spec(args.config, args.comfyui_url)
    if args.api:
        return apply_via_api(args.url, spec, args.dry_run)
    return apply_via_db(args.db, spec, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
