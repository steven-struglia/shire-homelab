#!/usr/bin/env bash
# Mark the routing telemetry log so the orchestration acceptance test can be
# audited afterwards. Run ONCE before pasting the test prompt into Open WebUI.
#
#   ./scripts/benchmark_orchestration.sh mark
#   ... run the test in Open WebUI (Antigravity frontier session) ...
#   ./scripts/benchmark_orchestration.sh audit
#
# Any telemetry line written after the mark is a LOCAL delegation: frontier
# (Gemini via Antigravity) never touches the router, so "what went to local"
# is exactly the marked window. "What stayed in frontier" is audited by
# absence + the frontier's own tool-call transcript in the Open WebUI UI.
set -euo pipefail

LOG="${HOME}/.local/state/homelab/router-telemetry.jsonl"
MARKER="${HOME}/.local/state/homelab/.orchestration_audit_mark"

mkdir -p "$(dirname "$MARKER")"

usage() { echo "usage: $0 mark|audit" >&2; exit 2; }

cmd="${1:-}"
case "$cmd" in
  mark)
    ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    epoch="$(date +%s)"
    printf '%s\n' "$epoch" > "$MARKER"
    echo "Marked telemetry audit window at $ts (epoch $epoch)."
    echo "Now run the orchestration test prompt in Open WebUI."
    ;;
  audit)
    [[ -f "$MARKER" ]] || { echo "No mark found. Run '$0 mark' first." >&2; exit 1; }
    epoch="$(cat "$MARKER")"
    echo "=== LOCAL delegations since mark (epoch $epoch) ==="
    if [[ -f "$LOG" ]]; then
      python3 - "$LOG" "$epoch" <<'PYEOF'
import json, sys

log_path, epoch = sys.argv[1], int(sys.argv[2])
rows = []
with open(log_path, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        if int(r.get("ts", 0)) >= epoch:
            rows.append(r)

def classify(r):
    """SIGNAL = explicit role (real worker delegation from the MCP).
    NOISE  = homelab/auto from Open WebUI's internal aiohttp client.
    UNKNOWN = homelab/auto from any other client (needs attention)."""
    requested = r.get("requested", "")
    peer = r.get("peer") or {}
    ua = peer.get("user_agent") or ""
    if requested != "homelab/auto":
        return "SIGNAL"
    if "aiohttp" in ua:
        return "NOISE"
    return "UNKNOWN"


if not rows:
    print("(no local routing since mark - nothing was delegated, or the frontier did not call the workers MCP)")
counts = {"SIGNAL": 0, "NOISE": 0, "UNKNOWN": 0}
for r in rows:
    tag = classify(r)
    counts[tag] += 1
    role = r.get("routed_role", "?")
    reason = r.get("reason", "?")
    backend = r.get("backend", "?")
    upstream = r.get("upstream_model", "?")
    ms = r.get("elapsed_ms", 0)
    status = r.get("status", "?")
    peer = r.get("peer") or {}
    ua = (peer.get("user_agent") or "")[:40]
    print(f"  [{tag:<7s}] {role:<18s} {reason:<14s} backend={backend} upstream={upstream} "
          f"{ms:>8.1f} ms  status={status}  ua={ua!r}")
print()
print(f"total: {len(rows)}  signal={counts['SIGNAL']}  noise(openwebui-auto)={counts['NOISE']}  unknown={counts['UNKNOWN']}")
if counts["UNKNOWN"]:
    print("WARNING: UNKNOWN auto calls present - an unidentified client is hitting the router.")
    print("         Run ./scripts/show_auto_peers.py to see their UA strings.")
PYEOF
    else
      echo "(telemetry log missing: $LOG)"
    fi
    echo
    echo "=== FRONTIER-side check (manual) ==="
    echo "In the Open WebUI chat transcript, verify:"
    echo "  1. Level A/B tasks show tool calls to homelab-workers (delegate_local /"
    echo "     parallel_local / execute_local_in_worktree) - match counts vs table above."
    echo "  2. The tiny-edit task shows NO tool call and an edited file (GREETING=hi)."
    echo "  3. The frontier states its plan; compare stated vs telemetry - any gap = rule"
    echo "     adherence failure (over- or under-delegation)."
    ;;
  *) usage ;;
esac