#!/usr/bin/env bash
# One-command homelab stack supervisor (PID files, port detection, logs, health checks).
#
# Usage:
#   ./scripts/homelab.sh bootstrap       # OS-aware idempotent install of all venvs
#   ./scripts/homelab.sh install-services # macOS: install launchd auto-start LaunchAgents
#   ./scripts/homelab.sh backup          # hot-backup webui.db + secrets (+ optional rclone upload)
#   ./scripts/homelab.sh verify          # run end-to-end stack verification suite
#   ./scripts/homelab.sh sync            # sync Open WebUI config, assistants, prompts, and UI filters (1 login)
#   ./scripts/homelab.sh up llm          # stops comfyui, starts qwen4 + router + workers-mcp + open-terminal + whisper + open-webui
#   ./scripts/homelab.sh up media        # stops qwen4, starts comfyui + router + workers-mcp + open-terminal + whisper + open-webui
#   ./scripts/homelab.sh up <service>    # start one service
#   ./scripts/homelab.sh restart <svc>   # restart one service
#   ./scripts/homelab.sh down [service]  # stop one service (or all)
#   ./scripts/homelab.sh status          # live port & PID health table
#   ./scripts/homelab.sh logs <service>  # tail last 40 lines of a service log
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
STATE_DIR="${HOMELAB_STATE_DIR:-$HOME/.local/state/homelab}"
PID_DIR="$STATE_DIR/pids"
LOG_DIR="$STATE_DIR/logs"
mkdir -p "$PID_DIR" "$LOG_DIR"

ALL_SERVICES=(qwen4 comfyui router workers-mcp data-mcp browser-mcp worktree-mcp open-terminal whisper open-webui)
LLM_PROFILE=(qwen4 router workers-mcp data-mcp browser-mcp worktree-mcp open-terminal whisper open-webui)
MEDIA_PROFILE=(comfyui router workers-mcp data-mcp browser-mcp worktree-mcp open-terminal whisper open-webui)

svc_cmd() {
  case "$1" in
    qwen4)         echo "$REPO/scripts/inference/start_qwen4_webui.sh" ;;
    comfyui)       echo "$REPO/scripts/media/start_comfyui.sh" ;;
    router)        echo "$REPO/scripts/gateway/start_router.sh" ;;
    workers-mcp)   echo "$REPO/scripts/gateway/start_workers_mcp.sh" ;;
    data-mcp)      echo "$REPO/scripts/gateway/start_data_analyst_mcp.sh" ;;
    browser-mcp)   echo "$REPO/scripts/gateway/start_playwright_mcp.sh" ;;
    worktree-mcp)  echo "$REPO/scripts/gateway/start_worktree_mcp.sh" ;;
    open-terminal) echo "$REPO/scripts/open-webui/start_open_terminal.sh" ;;
    whisper)       echo "$REPO/scripts/media/start_whisper.sh" ;;
    open-webui)    echo "$REPO/scripts/open-webui/start_open_webui.sh" ;;
    *) echo "Unknown service: $1" >&2; exit 1 ;;
  esac
}

svc_health_url() {
  case "$1" in
    qwen4)         echo "http://127.0.0.1:9932/health" ;;
    comfyui)       echo "http://127.0.0.1:8188/system_stats" ;;
    router)        echo "http://127.0.0.1:9900/health" ;;
    workers-mcp)   echo "http://127.0.0.1:9901/health" ;;
    data-mcp)      echo "http://127.0.0.1:9902/health" ;;
    browser-mcp)   echo "http://127.0.0.1:9903/health" ;;
    worktree-mcp)  echo "http://127.0.0.1:9904/health" ;;
    open-terminal) echo "http://127.0.0.1:8001/health" ;;
    whisper)       echo "http://127.0.0.1:8002/health" ;;
    open-webui)    echo "http://127.0.0.1:8080/health" ;;
  esac
}

svc_port() {
  case "$1" in
    qwen4) echo 9932 ;; comfyui) echo 8188 ;; router) echo 9900 ;;
    workers-mcp) echo 9901 ;; data-mcp) echo 9902 ;; browser-mcp) echo 9903 ;; worktree-mcp) echo 9904 ;;
    open-terminal) echo 8001 ;; whisper) echo 8002 ;; open-webui) echo 8080 ;;
  esac
}

is_healthy() {
  curl -fsS --max-time 2 "$(svc_health_url "$1")" >/dev/null 2>&1
}

port_pid() {
  local port=$1
  if command -v lsof >/dev/null 2>&1; then
    lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null | head -n 1 || true
  elif command -v ss >/dev/null 2>&1; then
    ss -tlnp "sport = :$port" 2>/dev/null | sed -n 's/.*pid=\([0-9]*\).*/\1/p' | head -n 1 || true
  fi
}

resolved_pid() {
  local svc=$1
  local pidfile="$PID_DIR/$svc.pid"
  if [[ -f "$pidfile" ]]; then
    local p
    p="$(cat "$pidfile")"
    if kill -0 "$p" 2>/dev/null; then
      echo "$p"
      return 0
    fi
  fi
  port_pid "$(svc_port "$svc")"
}

start_one() {
  local svc=$1
  local pidfile="$PID_DIR/$svc.pid"
  local logfile="$LOG_DIR/$svc.log"
  local cmd
  cmd="$(svc_cmd "$svc")"

  if is_healthy "$svc"; then
    printf '[ok]    %-14s already healthy on :%s (pid %s)\n' "$svc" "$(svc_port "$svc")" "$(resolved_pid "$svc" || echo -)"
    return 0
  fi

  printf '[start] %-14s -> %s\n' "$svc" "$logfile"
  nohup "$cmd" </dev/null >>"$logfile" 2>&1 &
  echo $! > "$pidfile"

  local waited=0
  local max_wait=30
  [[ "$svc" == "qwen4" || "$svc" == "open-webui" || "$svc" == "comfyui" ]] && max_wait=45
  while (( waited < max_wait )); do
    if is_healthy "$svc"; then
      printf '[up]    %-14s ready on :%s (%ss)\n' "$svc" "$(svc_port "$svc")" "$waited"
      return 0
    fi
    if ! kill -0 "$(cat "$pidfile")" 2>/dev/null; then
      printf '[fail]  %-14s exited early (see %s)\n' "$svc" "$logfile" >&2
      tail -n 10 "$logfile" >&2 || true
      return 1
    fi
    sleep 1
    (( waited += 1 ))
  done
  printf '[warn]  %-14s still starting after %ss (check: ./scripts/homelab.sh logs %s)\n' "$svc" "$max_wait" "$svc"
}

stop_one() {
  local svc=$1
  local pidfile="$PID_DIR/$svc.pid"
  local pid
  pid="$(resolved_pid "$svc")"
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in 1 2 3 4 5; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 1
    done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
    printf '[stop]  %-14s stopped (pid %s)\n' "$svc" "$pid"
  fi
  rm -f "$pidfile"
}

show_status() {
  printf '%-15s %-6s %-8s %-8s %s\n' "SERVICE" "PORT" "HEALTH" "PID" "LOG"
  printf '%-15s %-6s %-8s %-8s %s\n' "-------" "----" "------" "---" "---"
  for svc in "${ALL_SERVICES[@]}"; do
    local port health pid
    port="$(svc_port "$svc")"
    if is_healthy "$svc"; then health="UP"; else health="DOWN"; fi
    pid="$(resolved_pid "$svc")"
    [[ -n "$pid" ]] || pid="-"
    printf '%-15s %-6s %-8s %-8s %s\n' "$svc" ":$port" "$health" "$pid" "$LOG_DIR/$svc.log"
  done
}

run_bootstrap() {
  local os
  os="$(uname -s)"
  echo "Bootstrapping homelab stack on $os..."
  "$REPO/scripts/open-webui/install_open_webui.sh"
  "$REPO/scripts/open-webui/install_open_terminal.sh"
  "$REPO/scripts/media/install_whisper.sh"
  "$REPO/scripts/media/install_tools.sh"
  if [[ "$os" == "Linux" ]]; then
    "$REPO/scripts/media/install_comfyui.sh"
  else
    echo "macOS detected: skipping CUDA ComfyUI install (configure MLX/Splash on Mac Studio)."
  fi
  echo "Bootstrap complete. Start services with: ./scripts/homelab.sh up llm"
}

cmd="${1:-status}"
arg="${2:-}"

case "$cmd" in
  bootstrap)
    run_bootstrap
    ;;
  install-services)
    "$REPO/scripts/install_launchd.sh" ${arg:+"$arg"}
    ;;
  backup)
    "$REPO/scripts/backup_state.sh"
    ;;
  verify)
    "$REPO/scripts/verify_stack.sh" ${arg:+"$arg"}
    ;;
  sync)
    if [[ -z "${OPEN_WEBUI_TOKEN:-}" ]]; then
      read -r -p "Open WebUI Admin email: " _email
      read -r -s -p "Open WebUI Admin password: " _pass
      echo
      OPEN_WEBUI_TOKEN=$(python3 -c '
import json, sys, urllib.request
req = urllib.request.Request(
    "http://127.0.0.1:8080/api/v1/auths/signin",
    data=json.dumps({"email": sys.argv[1], "password": sys.argv[2]}).encode(),
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=15) as r:
    print(json.loads(r.read().decode())["token"])
' "$_email" "$_pass")
      export OPEN_WEBUI_TOKEN
    fi
    "$REPO/scripts/open-webui/sync_open_webui_config.py"
    "$REPO/scripts/open-webui/sync_open_webui_assistants.py"
    "$REPO/scripts/open-webui/sync_open_webui_prompts.py"
    "$REPO/scripts/open-webui/sync_open_webui_functions.py"
    "$REPO/scripts/sync_antigravity.py"
    ;;
  up)
    case "$arg" in
      llm|"")
        stop_one comfyui
        for s in "${LLM_PROFILE[@]}"; do start_one "$s"; done
        ;;
      media)
        stop_one qwen4
        for s in "${MEDIA_PROFILE[@]}"; do start_one "$s"; done
        ;;
      *)
        start_one "$arg"
        ;;
    esac
    ;;
  restart)
    [[ -n "$arg" ]] || { echo "Usage: $0 restart <service>" >&2; exit 1; }
    stop_one "$arg"
    start_one "$arg"
    ;;
  down)
    if [[ -n "$arg" ]]; then
      stop_one "$arg"
    else
      for s in "${ALL_SERVICES[@]}"; do stop_one "$s"; done
    fi
    ;;
  status)
    show_status
    ;;
  logs)
    [[ -n "$arg" ]] || { echo "Usage: $0 logs <service>" >&2; exit 1; }
    tail -n 40 "$LOG_DIR/$arg.log"
    ;;
  *)
    echo "Usage: $0 {bootstrap|install-services|backup|verify|sync|up [llm|media|<service>]|restart <service>|down [<service>]|status|logs <service>}" >&2
    exit 1
    ;;
esac
