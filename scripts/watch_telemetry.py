#!/usr/bin/env python3
"""Live view of router telemetry for orchestration testing.

Usage: ./scripts/watch_telemetry.py [since_epoch]
Defaults to showing everything after the current audit mark.
Stdlib only.
"""
import json
import sys
import time
from pathlib import Path

LOG = Path.home() / ".local/state/homelab/router-telemetry.jsonl"
MARK = Path.home() / ".local/state/homelab/.orchestration_audit_mark"


def main() -> int:
    if len(sys.argv) > 1:
        try:
            cut = int(sys.argv[1])
        except ValueError:
            print(f"invalid epoch: {sys.argv[1]}")
            return 2
    elif MARK.exists():
        cut = int(MARK.read_text().strip())
    else:
        cut = 0

    print(f"showing telemetry with ts >= {cut} "
          f"({time.strftime('%H:%M:%S', time.localtime(cut))})")
    if not LOG.exists():
        print(f"(no telemetry log at {LOG})")
        return 0

    rows = []
    with LOG.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if int(r.get("ts", 0)) >= cut:
                rows.append(r)

    if not rows:
        print("(nothing yet - no local routing since cut)")
        return 0

    for r in rows:
        t = time.strftime("%H:%M:%S", time.localtime(r["ts"]))
        role = r.get("routed_role", "?")
        reason = r.get("reason", "?")
        req = r.get("requested", "?")
        ms = r.get("elapsed_ms", 0)
        status = r.get("status", "?")
        stream = r.get("stream")
        print(f"{t}  requested={req:<16} role={role:<18} reason={reason:<14} "
              f"{ms:>9.1f}ms status={status} stream={stream}")
    print(f"total: {len(rows)} local call(s) in window")
    return 0


if __name__ == "__main__":
    sys.exit(main())