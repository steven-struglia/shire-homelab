#!/usr/bin/env python3
"""Sync homelab Antigravity MCP server config and global orchestration skills
into ~/.gemini/config/ without overwriting unrelated user MCP servers.

Usage:
  ./scripts/sync_antigravity.py
  ./scripts/sync_antigravity.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC_MCP = REPO / "configs" / "antigravity" / "mcp_config.json"
SRC_SKILLS = REPO / "configs" / "antigravity" / "skills"
SRC_RULES = REPO / "configs" / "antigravity" / "GEMINI.md"
SRC_HOOKS_JSON = REPO / "configs" / "antigravity" / "hooks.json"
SRC_HOOKS_DIR = REPO / "configs" / "antigravity" / "hooks"


def sync_mcp(dest_dir: Path, dry_run: bool) -> None:
    desired = json.loads(SRC_MCP.read_text(encoding="utf-8"))
    desired_servers = desired.get("mcpServers") or {}

    dest_file = dest_dir / "mcp_config.json"
    existing: dict = {}
    if dest_file.exists():
        raw = dest_file.read_text(encoding="utf-8").strip()
        if raw:
            existing = json.loads(raw)

    merged_servers = dict(existing.get("mcpServers") or {})
    merged_servers.update(desired_servers)
    merged = {**existing, "mcpServers": merged_servers}

    if dry_run:
        print(f"[dry-run] Would write {dest_file}:")
        print(json.dumps(merged, indent=2))
        return

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    os.chmod(dest_file, 0o600)
    print(f"OK   antigravity mcp    -> {dest_file} (servers: {sorted(merged_servers)})")


def sync_skills(dest_dir: Path, dry_run: bool) -> None:
    if not SRC_SKILLS.exists():
        return
    dest_skills = dest_dir / "skills"
    synced = []
    for skill_dir in sorted(p for p in SRC_SKILLS.iterdir() if p.is_dir()):
        target = dest_skills / skill_dir.name
        synced.append(skill_dir.name)
        if dry_run:
            print(f"[dry-run] Would sync skill {skill_dir} -> {target}")
            continue
        dest_skills.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(skill_dir, target)
    if not dry_run:
        print(f"OK   antigravity skills -> {dest_skills} (skills: {synced})")


def sync_rules(dest_dir: Path, dry_run: bool) -> None:
    if not SRC_RULES.exists():
        return
    dest_file = dest_dir / "GEMINI.md"
    if dry_run:
        print(f"[dry-run] Would sync global rules {SRC_RULES} -> {dest_file}")
        return
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_RULES, dest_file)
    print(f"OK   antigravity rules  -> {dest_file}")


def sync_hooks(dest_dir: Path, dry_run: bool) -> None:
    if SRC_HOOKS_DIR.exists():
        dest_hooks = dest_dir / "hooks"
        for src_file in sorted(p for p in SRC_HOOKS_DIR.iterdir() if p.is_file()):
            target = dest_hooks / src_file.name
            if dry_run:
                print(f"[dry-run] Would copy hook {src_file} -> {target}")
                continue
            dest_hooks.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, target)
            if src_file.suffix in (".py", ".sh"):
                os.chmod(target, 0o755)
        print(f"OK   antigravity hooks  -> {dest_hooks}")

    if SRC_HOOKS_JSON.exists():
        desired = json.loads(SRC_HOOKS_JSON.read_text(encoding="utf-8"))
        dest_file = dest_dir / "hooks.json"
        existing: dict = {}
        if dest_file.exists():
            raw = dest_file.read_text(encoding="utf-8").strip()
            if raw:
                existing = json.loads(raw)
        merged = {**existing, **desired}
        if dry_run:
            print(f"[dry-run] Would write {dest_file}:")
            print(json.dumps(merged, indent=2))
            return
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
        os.chmod(dest_file, 0o600)
        print(f"OK   antigravity hooks.json -> {dest_file}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config-dir", default=os.environ.get("ANTIGRAVITY_CONFIG_DIR", str(Path.home() / ".gemini" / "config")))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dest_dir = Path(args.config_dir).expanduser()
    sync_mcp(dest_dir, args.dry_run)
    sync_skills(dest_dir, args.dry_run)
    sync_rules(dest_dir, args.dry_run)
    sync_hooks(dest_dir, args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
