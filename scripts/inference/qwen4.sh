#!/usr/bin/env bash
# Open normal Pi on Qwen4, starting the local server only when needed.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
url=http://127.0.0.1:9932
log="$root/build/qwen4-on-demand.log"
server_pid=

cleanup() {
  if [[ -n "$server_pid" ]]; then
    kill "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p -- "$root/build"
exec 9>"$root/build/qwen4-on-demand.lock"
if ! flock -n 9; then
  printf 'Another Qwen4 launcher session is already open.\n' >&2
  exit 1
fi

health() {
  curl -sS --max-time 2 -o /dev/null -w '%{http_code}' "$url/health" 2>/dev/null || true
}

status=$(health)
case "$status" in
  200|503) ;;
  000)
    printf 'Starting Qwen4 locally; startup may take a minute.\n'
    "$root/scripts/inference/try_qwen4.sh" </dev/null >"$log" 2>&1 9>&- &
    server_pid=$!
    ;;
  *) printf 'Unexpected HTTP %s from %s/health.\n' "$status" "$url" >&2; exit 1 ;;
esac

start=$SECONDS
until [[ $(health) == 200 ]]; do
  if [[ -n "$server_pid" ]] && ! kill -0 "$server_pid" 2>/dev/null; then
    printf 'Qwen4 failed to start. See %s\n' "$log" >&2
    tail -n 12 "$log" >&2
    exit 1
  fi
  if (( SECONDS - start >= 180 )); then
    printf 'Timed out waiting for Qwen4 at %s.\n' "$url" >&2
    [[ -z "$server_pid" ]] || printf 'Startup log: %s\n' "$log" >&2
    exit 1
  fi
  sleep 2
done

pi --provider local-qwen4 --model 'Qwen4 Local' "$@" 9>&-
