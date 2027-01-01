#!/usr/bin/env python3
"""Show every homelab/auto request in telemetry with its captured peer info.

Usage: ./scripts/show_auto_peers.py [since_epoch]
Stdlib only. Pairs with watch_telemetry.py for orchestration auditing.
"""
import json
import sys
import time
from pathlib import Path

LOG = Path.home() / ".local/state/homelab/router-telemetry.jsonl"


def main() -> int:
    cut = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    if not LOG.exists():
        print(f"(no telemetry log at {LOG})")
        return 0
    n = 0
    with LOG.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("requested") != "homelab/auto" or int(r.get("ts", 0)) < cut:
                continue
            n += 1
            t = time.strftime("%H:%M:%S", time.localtime(r["ts"]))
            peer = r.get("peer")
            if peer is None:
                print(f"{t}  role={r.get('routed_role','?'):<18} reason={r.get('reason','?'):<14} peer=(none - pre-restart record)")
            else:
                ua = peer.get("user_agent") or "(empty)"
                xff = peer.get("forwarded_for")
                print(f"{t}  role={r.get('routed_role','?'):<18} reason={r.get('reason','?'):<14} "
                      f"addr={peer.get('addr')} ua={ua!r} xff={xff!r}")
    if n == 0:
        print("(no homelab/auto requests in window)")
    else:
        print(f"total auto requests: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())