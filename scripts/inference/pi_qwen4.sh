#!/usr/bin/env bash
# Open a tutor session against the standalone Qwen4 server, not the Pi router.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
agent_dir="$root/build/pi-qwen4"
base_url=http://127.0.0.1:9932/v1

if ! models=$(curl -fsS --max-time 4 "$base_url/models"); then
  printf 'Qwen4 is not reachable. Start it with scripts/inference/try_qwen4.sh first.\n' >&2
  exit 1
fi

umask 077
mkdir -p -- "$agent_dir"
python3 -c '
import json, pathlib, sys
models = [m for m in json.load(sys.stdin)["data"]
          if m["id"] == "qwen4-local" or "qwen4-35b-a3b" in m["id"].lower()]
if len(models) != 1:
    sys.exit("Expected one Qwen4-35B-A3B model on port 9932.")
model = models[0]
config = {"providers": {"local-qwen4": {
    "baseUrl": sys.argv[1],
    "api": "openai-completions",
    "apiKey": "local-no-auth",
    "compat": {"maxTokensField": "max_tokens", "supportsStore": False},
    "models": [{"id": model["id"], "name": "Qwen4 Local",
                "contextWindow": model.get("meta", {}).get("n_ctx", 131072),
                "maxTokens": 4096}],
}}}
pathlib.Path(sys.argv[2]).write_text(json.dumps(config, indent=2) + "\n")
' "$base_url" "$agent_dir/models.json" <<< "$models"

exec pi --agent-dir "$agent_dir" --provider local-qwen4 --model 'Qwen4 Local' \
  --no-extensions --no-tools "$@"
