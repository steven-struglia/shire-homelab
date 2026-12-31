#!/usr/bin/env bash
# Capture and analyze exactly what Pi sends to the local model (Experiment F).
#
# Setup (router moved off Pi's port so the proxy can sit in between):
#   terminal 1:  PORT=9930 scripts/start_server.sh
#   terminal 2:  tools/capture_pi_request.sh
# Pi keeps pointing at 127.0.0.1:9931, which is now this proxy.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/evaluations/results/pi_request_$(date +%Y%m%d_%H%M%S)"
MODEL="${MODEL:-llama.cpp/qwen3.5-9b-q5}"
PROMPT="Reply with OK."

curl -fsS 127.0.0.1:9930/health >/dev/null || { echo "Router not on :9930. Run: PORT=9930 scripts/start_server.sh" >&2; exit 1; }
if curl -fsS 127.0.0.1:9931/health >/dev/null 2>&1; then
  echo "Something is still serving on :9931 (old router?). Stop it first." >&2; exit 1
fi

mkdir -p "$OUT"
python3 "$REPO/tools/capture_proxy.py" "$OUT/proxy" > "$OUT/proxy.log" 2>&1 &
PROXY=$!
trap 'kill $PROXY 2>/dev/null || true' EXIT
for _ in $(seq 20); do curl -fsS 127.0.0.1:9931/health >/dev/null 2>&1 && break; sleep 0.25; done

capture() {  # $1 = label, $2 = working directory
  local before after
  before=$(ls "$OUT/proxy" 2>/dev/null | wc -l)
  echo "[$1] pi --print in $2"
  (cd "$2" && timeout 180 pi --print --no-session --model "$MODEL" --thinking off "$PROMPT") > "$OUT/$1.reply.txt" 2>&1
  after=$(ls "$OUT/proxy" | wc -l)
  # Keep the first chat-completions request of this run under a stable name.
  local first
  first=$(ls "$OUT/proxy" | grep -i 'chat_completions' | sed -n "$((before + 1)),\$p" | head -1 || true)
  [[ -n "$first" ]] && cp "$OUT/proxy/$first" "$OUT/$1.request.json"
  echo "  captured $((after - before)) POST request(s); reply: $(head -c 80 "$OUT/$1.reply.txt")"
}

BARE=$(mktemp -d /tmp/pi_bare.XXXX)
capture bare "$BARE"         # no AGENTS.md, no project packages
capture repo "$REPO"         # this repo: AGENTS.md + .pi/settings.json packages

python3 "$REPO/tools/analyze_pi_request.py" "$OUT"/bare.request.json "$OUT"/repo.request.json | tee "$OUT/analysis.txt"
