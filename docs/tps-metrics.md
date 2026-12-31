# Tokens Per Second (TPS) Metrics for Pi + Qwen

Pi doesn't have a built-in tokens per second display, but you have two options:

## Option 1: Custom Extension (Recommended for Per-Request TPS)

This extension tracks token generation rate during each model response.

### Setup

1. **Copy the extension to your Pi extensions directory:**

```bash
# Global (works for all sessions)
cp /home/lab/projects/homelab/tokens-per-second-extension.ts ~/.pi/agent/extensions/

# OR project-local (works only in current project)
cp /home/lab/projects/homelab/tokens-per-second-extension.ts .pi/extensions/
```

2. **Reload Pi to load the extension:**

```bash
pi /reload
```

3. **Enable TPS display:**

```bash
pi /tps
```

Or explicitly enable/disable:

```bash
pi /tps toggle true   # Enable
pi /tps toggle false  # Disable
```

### Features

- ⚡ Real-time TPS display during model generation
- 📊 Total token count
- ⏱️ Elapsed time
- 🏁 Session summary with average TPS

### Works With

- Any model provider (llama.cpp, OpenAI, Anthropic, etc.)
- Qwen models via llama.cpp
- Streaming responses

---

## Option 2: llama.cpp Server Metrics (For Server-Side Monitoring)

If you're using llama.cpp as your provider, you can monitor server-side metrics.

### Setup

1. **Make sure llama.cpp is running:**

```bash
llama serve
```

2. **Run the monitoring script:**

```bash
cd /home/lab/projects/homelab/scripts
./monitor-tokens-per-second.sh [interval]
```

Example:

```bash
./monitor-tokens-per-second.sh 2  # Check every 2 seconds
```

### Features

- 🔍 Server load monitoring
- 🖥️ GPU utilization
- 💾 VRAM usage
- Continuous polling (adjustable interval)

### Note

This shows **server-side metrics**, not per-request token counts. For per-request TPS, use the custom extension.

---

## Troubleshooting

### Extension not showing TPS

1. Make sure Pi is running with `/reload`
2. Check that the extension file exists in the correct directory
3. Try enabling with `/tps toggle true`

### llama.cpp not responding

1. Verify llama.cpp is running: `curl http://127.0.0.1:9931/health`
2. Check that `LLAMA_BASE_URL` is set correctly
3. Make sure you're not running llama.cpp with `--model` (single-model mode)

### No token count in usage

Some providers don't send token usage in streaming responses. The extension will only show data when available.

---

## Environment Variables

For llama.cpp monitoring script:

```bash
export LLAMA_BASE_URL=http://127.0.0.1:9931  # Change if using different port
```

---

## Alternative: Manual Calculation

If you want to calculate TPS manually:

1. Start a long generation
2. Note the token count at time T1
3. Wait a few seconds
4. Note the token count at time T2
5. TPS = (T2_tokens - T1_tokens) / (T2_time - T1_time) in seconds

---

## Example Output

```
⚡ TPS: 42.3 | 📊 Total: 1,247 | ⏱️ Time: 29.7s

⚡ TPS: 38.5 | 📊 Total: 1,485 | ⏱️ Time: 39.1s

⚡ TPS: 45.1 | 📊 Total: 1,732 | ⏱️ Time: 48.2s

🏁 Session complete: 1,732 tokens in 48.2s (avg: 36.0 TPS)
```
