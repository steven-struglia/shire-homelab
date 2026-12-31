#!/bin/bash
#
# Monitor tokens per second for llama.cpp server
# Requires: llama.cpp server running on default port 9931
#
# Usage:
#   ./monitor-tokens-per-second.sh [interval]
#   interval: polling interval in seconds (default: 1)
#
# This script polls the llama.cpp health endpoint to get real-time metrics.
# Note: This shows server-side metrics, not per-request token counts.
#
# For per-request TPS, use the tokens-per-second-extension.ts instead.

LLAMA_URL="${LLAMA_BASE_URL:-http://127.0.0.1:9931}"
INTERVAL=${1:-1}

echo "🔍 Monitoring llama.cpp server at $LLAMA_URL"
echo "   Press Ctrl+C to stop"
echo ""

# Clear screen
clear

while true; do
  # Get health metrics from llama.cpp
  HEALTH=$(curl -s "$LLAMA_URL/health" 2>/dev/null)
  
  if [ $? -eq 0 ]; then
    # Parse server stats if available
    STATS=$(curl -s "$LLAMA_URL" 2>/dev/null | grep -o '"stats":{[^}]*}' | head -1)
    
    # Extract relevant metrics
    if [ -n "$STATS" ]; then
      LOAD=$(echo "$STATS" | grep -o '"load":[0-9.]*' | grep -o '[0-9.]*')
      GPU=$(echo "$STATS" | grep -o '"gpu":[0-9.]*' | grep -o '[0-9.]*')
      VRAM=$(echo "$STATS" | grep -o '"vram":[0-9.]*' | grep -o '[0-9.]*')
    else
      LOAD="N/A"
      GPU="N/A"
      VRAM="N/A"
    fi
    
    # Show current time
    TIME=$(date '+%H:%M:%S')
    
    # Display metrics
    printf "\r\033[2K  🕐 Time: $TIME | ⚡ Load: ${LOAD:-N/A} | 🖥️ GPU: ${GPU:-N/A} | 💾 VRAM: ${VRAM:-N/A}%b"
    
    sleep "$INTERVAL"
  else
    echo "⚠️  Cannot connect to llama.cpp server at $LLAMA_URL"
    sleep 5
  fi
done
