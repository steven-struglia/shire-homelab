#!/usr/bin/env python3
"""Catch whoever connects to the router port while a request is in flight.

Polls `ss -tnp` at high frequency for ESTABLISHED connections to/from the
router port and records the owning PID + cmdline the moment one appears.

Usage: ./scripts/capture_router_peer.sh [seconds]   (default 240)
Writes matches to ~/.local/state/homelab/router-peer-capture.log
"""
import re
import subprocess
import sys
import time
from pathlib import Path

PORT = "9900"
OUT = Path.home() / ".local/state/homelab" / "router-peer-capture.log"
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 240.0
INTERVAL = 0.05


def pid_cmdline(pid: str) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(
            "utf-8", "replace"
        ).strip()
    except OSError:
        return "(cmdline unreadable)"


def main() -> int:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    deadline = time.time() + DURATION
    print(f"capturing connections to :{PORT} for {DURATION:.0f}s -> {OUT}")
    with OUT.open("a", encoding="utf-8") as log:
        while time.time() < deadline:
            try:
                out = subprocess.run(
                    ["ss", "-tnp", "state", "established"],
                    capture_output=True, text=True, timeout=5,
                ).stdout
            except Exception:
                time.sleep(INTERVAL)
                continue
            for line in out.splitlines():
                if f":{PORT}" not in line:
                    continue
                m = re.search(r"pid=(\d+)", line)
                if not m:
                    continue
                pid = m.group(1)
                key = f"{pid}|{line.strip()}"
                if key in seen:
                    continue
                seen.add(key)
                ts = time.strftime("%H:%M:%S", time.localtime())
                entry = f"{ts}  pid={pid}  {pid_cmdline(pid)}\n    raw: {line.strip()}\n"
                print(entry, end="")
                log.write(entry)
                log.flush()
            time.sleep(INTERVAL)
    print(f"capture done. distinct pids seen: {sorted({k.split('|')[0] for k in seen}) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())