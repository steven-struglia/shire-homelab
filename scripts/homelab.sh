#!/usr/bin/env bash
# One-command homelab stack supervisor (PID files, logs, health checks).
#
# Usage:
#   ./scripts/homelab.sh up llm         # qwen4 + router + workers-mcp + open-terminal + whisper + open-webui
#   ./scripts/homelab.sh up media       # stops qwen4, starts comfyui + router + workers-mcp + open-terminal + whisper + open-webui
#   ./scripts/homelab.sh up <service>   # start one service
#   ./scripts/homelab.sh down [service] # stop one service (or all)
#   ./scripts/homelab.sh status         # live port & PID health table
#   ./scripts/homelab.sh logs <service> # tail last 40 lines of a service log
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
STATE_DIR="${HOMELAB_STATE_DIR:-$HOME/.local/state/homelab}"
PID_DIR="$STATE_DIR/pids"
LOG_DIR="$STATE_DIR/logs"
mkdir -p "$PID_DIR" "$LOG_DIR"

ALL_SERVICES=(qwen4 comfyui router workers-mcp open-terminal whisper open-webui)
LLM_PROFILE=(qwen4 router workers-mcp open-terminal whisper open-webui)
MEDIA_PROFILE=(comfyui router workers-mcp open-terminal whisper open-webui)

svc_cmd() {
  case "$1" in
    qwen4)         echo "$REPO/scripts/inference/start_qwen4_webui.sh" ;;
    comfyui)       echo "$REPO/scripts/media/start_comfyui.sh" ;;
    router)        echo "$REPO/scripts/gateway/start_router.sh" ;;
    workers-mcp)   echo "$REPO/scripts/gateway/start_workers_mcp.sh" ;;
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
    open-terminal) echo "http://127.0.0.1:8001/health" ;;
    whisper)       echo "http://127.0.0.1:8002/health" ;;
    open-webui)    echo "http://127.0.0.1:8080/health" ;;
  esac
}

svc_port() {
  case "$1" in
    qwen4) echo 9932 ;; comfyui) echo 8188 ;; router) echo 9900 ;;
    workers-mcp) echo 9901 ;; open-terminal) echo 8001 ;; whisper) echo 8002 ;; open-webui) echo 8080 ;;
  esac
}

is_healthy() {
  curl -fsS --max-time 2 "$(svc_health_url "$1")" >/dev/null 2>&1
}

start_one() {
  local svc=$1
  local pidfile="$PID_DIR/$svc.pid"
  local logfile="$LOG_DIR/$svc.log"
  local cmd
  cmd="$(svc_cmd "$svc")"

  if is_healthy "$svc"; then
    printf '[ok]   %-14s already healthy on :%s\n' "$svc" "$(svc_port "$svc")"
    return 0
  fi

  printf '[start] %-13s -> %s\n' "$svc" "$logfile"
  nohup "$cmd" </dev/null >>"$logfile" 2>&1 &
  echo $! > "$pidfile"

  local waited=0
  local max_wait=30
  [[ "$svc" == "qwen4" || "$svc" == "open-webui" ]] && max_wait=45
  while (( waited < max_wait )); do
    if is_healthy "$svc"; then
      printf '[up]   %-14s ready on :%s (%ss)\n' "$svc" "$(svc_port "$svc")" "$waited"
      return 0
    fi
    if ! kill -0 "$(cat "$pidfile")" 2>/dev/null; then
      printf '[fail] %-14s exited early (see %s)\n' "$svc" "$logfile" >&2
      tail -n 10 "$logfile" >&2 || true
      return 1
    fi
    sleep 1
    (( waited += 1 ))
  done
  printf '[warn] %-14s still starting after %ss (check: ./scripts/homelab.sh logs %s)\n' "$svc" "$max_wait" "$svc"
}

stop_one() {
  local svc=$1
  local pidfile="$PID_DIR/$svc.pid"
  if [[ -f "$pidfile" ]]; then
    local pid
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      sleep 1
      kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
      printf '[stop] %-14s stopped (pid %s)\n' "$svc" "$pid"
    fi
    rm -f "$pidfile"
  fi
}

show_status() {
  printf '%-15s %-6s %-10s %-8s %s\n' "SERVICE" "PORT" "HEALTH" "PID" "LOG"
  printf '%-15s %-6s %-10s %-8s %s\n' "-------" "----" "------" "---" "---"
  for svc in "${ALL_SERVICES[@]}"; do
    local port health pid
    port="$(svc_port "$svc")"
    if is_healthy "$svc"; then health="UP"; else health="DOWN"; fi
    pid="-"
    if [[ -f "$PID_DIR/$svc.pid" ]] && kill -0 "$(cat "$PID_DIR/$svc.pid")" 2>/dev/null; then
      pid="$(cat "$PID_DIR/$svc.pid")"
    fi
    printf '%-15s %-6s %-10s %-8s %s\n' "$svc" ":$port" "$health" "$pid" "$LOG_DIR/$svc.log"
  done
}

cmd="${1:-status}"
arg="${2:-}"

case "$cmd" in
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
    echo "Usage: $0 {up [llm|media|<service>]|down [<service>]|status|logs <service>}" >&2
    exit 1
    ;;
esac
