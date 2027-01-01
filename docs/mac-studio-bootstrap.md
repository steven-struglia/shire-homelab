# Mac Studio Bootstrap Runbook (Open WebUI + the Cowork Stack)

Reproducible clone-and-run checklist for moving the Open WebUI + Notion MCP + web-search + Tether stack from the Windows/WSL2 RTX 4080 homelab onto the Mac Studio (128 GB unified memory).

---

## Architecture

```text
The owner's MacBook (macOS)                    Mac Studio (128 GB unified memory)
┌──────────────────────────────┐           ┌──────────────────────────────────────┐
│ Open WebUI Tether (native)   │  HTTPS    │ Tailscale Serve (:443 -> 127.0.0.1)  │
│  ├─ Sandboxed local folder   │ ────────► │   └─ Open WebUI (127.0.0.1:8080)     │
│  └─ Quick capture (Cmd+Sh+I) │ Tailscale │        ├─ DuckDuckGo / SearXNG       │
│ Notion Desktop App           │           │        ├─ Notion MCP (OAuth 2.1)     │
│  └─ Live sync ◄──────────────────────────┼────────┘                             │
└──────────────────────────────┘           │        └─ Local /v1 inference        │
                                           │           (llama-server / mlx-lm)    │
                                           └──────────────────────────────────────┘
```

- **State boundary:** All runtime packages and user data live outside Git in `~/.local/share/homelab-open-webui/` (`venv/` + `data/webui.db`), and secrets live in `~/.config/homelab/`.
- **Inference contract:** Open WebUI talks strictly to OpenAI-compatible `/v1` endpoints. Swapping or adding models requires zero changes to the owner's accounts, chats, or MCP connectors.

---

## Verified RTX 4080 Baseline (2026-12-30)

- **Open WebUI:** `0.14.3` (Python `3.12`, `uv 0.14.0`)
- **Local model:** `Qwen4-35B-A3B-UD-IQ2_XXS` (`qwen4-local`), `ctx=131072`, `kv=q4_0`
- **Tool-calling benchmark (`benchmarks/eval_tool_calling.py`):** **5/5 passed** (`0.78s–2.77s` per case; saved in `benchmarks/results/raw/tool_calling_qwen4-local_20261231_011445.json`)
- **Verified live:** DuckDuckGo web search (`defaultFeatureIds: ["web_search"]`) and Notion MCP OAuth 2.1 (`https://mcp.notion.com/mcp`)

---

## 1. Mac Studio Setup

### Prerequisites
- Install **uv** (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- Install **Tailscale** (signed into the same tailnet as The owner's MacBook)
- Start your Mac Studio OpenAI-compatible inference server (**MLX** via `mlx_lm.server`, **Splash**, or `llama-server` with Metal) bound to `127.0.0.1` with tool-calling support enabled

### Clone, bootstrap, & migrate state
```bash
git clone https://github.com/<your-username>/shire.git
cd shire
./scripts/shire.sh bootstrap   # installs Open WebUI, Open Terminal, Whisper, and Data/Browser MCP venvs
```

To carry over your existing users, chats, Memories, and Notion OAuth from the Windows PC:
```bash
# On Windows/WSL2 PC:
./scripts/shire.sh backup
# Copy ~/.local/state/homelab/backups/homelab-state-*.tar.gz to Mac Studio, then run:
./scripts/restore_state.sh /path/to/homelab-state-*.tar.gz
```

*(Once you upgrade to Google AI Ultra 20–30 TB, configure an encrypted `rclone crypt` remote on Google Drive and run `RCLONE_REMOTE="gdrive-crypt:homelab-backups" ./scripts/shire.sh backup`.)*

### Point Open WebUI at your Mac Studio backend(s)
Create `~/.config/homelab/open-webui.env` (outside Git) to override the default RTX 4080 backend URLs or add API keys:

```bash
# Example: Mac Studio local llama-server + optional RTX 4080 over Tailscale
OPENAI_API_BASE_URLS="http://127.0.0.1:9931/v1"
OPENAI_API_KEYS="local-mac-studio"

# Optional: set WEBUI_URL to your Tailscale HTTPS URL for clean OAuth callbacks
# WEBUI_URL="https://<mac-studio>.<tailnet>.ts.net"
```

*(If migrating existing users/chats from the Windows PC instead of starting fresh, copy `~/.local/share/homelab-open-webui/data/` and `~/.config/homelab/open-webui-secret` to the Mac Studio before first launch.)*

### Enable 24/7 auto-start (`launchd`), sync, & verify
```bash
./scripts/shire.sh install-services   # installs ~/Library/LaunchAgents/com.homelab.*.plist (RunAtLoad + KeepAlive)
./scripts/shire.sh sync               # syncs router, MCP servers, Whisper STT, assistants, skills, and usage_display
./scripts/shire.sh verify --strict    # asserts all services + MCP servers + routing eval pass
```

Re-run the tool-calling benchmark against your Mac Studio model to compare against the RTX 4080 baseline:
```bash
./benchmarks/eval_tool_calling.py --url http://127.0.0.1:9900/v1 --model homelab/general
```

---

## 2. Expose HTTPS to The owner's MacBook (Home Wi-Fi + Remote)

Keep Open WebUI bound to `127.0.0.1:8080` and publish it privately over your tailnet with automatic TLS:

```bash
tailscale serve --bg 8080
tailscale serve status
```

This gives a single `https://<mac-studio>.<tailnet>.ts.net` URL that works identically on home Wi-Fi and remotely, with valid HTTPS for Notion OAuth 2.1.

---

## 3. Configure Notion MCP & The owner's MacBook (Tether)

### Enable Notion MCP (one-time Admin step)
1. In **Admin Panel → Settings → Integrations**, open **Notion** (`https://mcp.notion.com/mcp`).
2. Toggle it **ON**, click **Register Client**, click **Access** to allow the owner's account, and click **Save**.
3. When the owner signs in and opens **Coaching Assistant**, they authorize **their own** Notion workspace via OAuth 2.1.

### Install Open WebUI Tether on The owner's MacBook
1. Download **Open WebUI Tether** (macOS Apple Silicon/Intel) from `https://github.com/open-webui/tether/releases` and move it to `/Applications`.
2. Open Tether → enter `https://<mac-studio>.<tailnet>.ts.net` → sign in with the owner's Open WebUI account.
3. In **Tether Settings → Open Terminal → Sandbox**:
   - Enable **Restrict file access** and select a single dedicated folder (e.g., `~/CoachingWorkspace/`).
   - Enable **Run in background**.
4. In a chat, the owner selects a MacBook under **Your devices** to work on local files inside that sandboxed folder (and can use **`Cmd + Shift + I`** to capture screen snippets when using a vision-capable model).

---

## 4. Repurpose the RTX 4080 PC as a Media & Render Accelerator

Once the Mac Studio takes over all LLM serving, point Open WebUI and the owner's creative tools at the RTX 4080 over Tailscale for workloads where CUDA Tensor Cores and OptiX RT Cores shine:

- **Image generation (ComfyUI + Flux/SDXL):** Run ComfyUI on the RTX 4080 (`:8188` over Tailscale) and sync Open WebUI's declarative image connection (`configs/open-webui/images.json` + `configs/comfyui/flux1_schnell_api.json`) with `./scripts/open-webui/sync_open_webui_images.py --comfyui-url http://<rtx4080-ts-ip>:8188` so the owner can generate thumbnails and creative assets directly inside Open WebUI.
- **Blender Cycles GPU rendering (OptiX):** Run **Flamenco** (Blender Studio's open-source render manager) with the RTX 4080 as an OptiX worker so the owner can model on a MacBook and offload ray-traced Cycles renders to the 4080 over Tailscale.
- **Fast audio transcription (CUDA `faster-whisper`):** Run an OpenAI-compatible Whisper endpoint on the 4080 (`:8002/v1`) and uncomment `AUDIO_STT_*` in `~/.config/homelab/open-webui.env` for fast voice-memo and Reels transcription.
- **ML / CUDA research:** Leaves the 4080 completely free for PyTorch/LoRA/kernel work without ever interrupting the owner's chat sessions on the Mac Studio.

---

## Files in Git vs. Local State

| In Git (portable) | Local only (never commit) |
|---|---|
| `configs/open-webui/backends.env` | `~/.config/homelab/open-webui.env` |
| `configs/open-webui/assistants.json` | `~/.config/homelab/open-webui-secret` |
| `configs/open-webui/images.json` | `~/.local/share/homelab-open-webui/venv/` |
| `scripts/open-webui/install_open_webui.sh` | `~/.local/share/homelab-open-webui/data/` |
| `scripts/open-webui/start_open_webui.sh` | |
| `scripts/open-webui/sync_open_webui_assistants.py` | |
| `scripts/open-webui/sync_open_webui_images.py` | |
| `scripts/inference/` | |
| `benchmarks/eval_tool_calling.py` | |
