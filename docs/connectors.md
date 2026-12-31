# Everyday Connectors Guide (Open WebUI MCP)

Open WebUI `0.14.3` includes a built-in **MCP Connectors** catalog (**Admin Panel → Settings → Integrations**) with native per-user **OAuth 2.1** support.

## Already Wired as IaC (`configs/open-webui/backends.env` + `./scripts/homelab.sh sync`)

| Connector ID | Endpoint | Auth | Purpose |
|---|---|---|---|
| `notion` | `https://mcp.notion.com/mcp` | OAuth 2.1 (per-user) | Live two-way Notion pages & coaching databases |
| `homelab-workers` | `http://127.0.0.1:9901/mcp` | Localhost | Delegate subtasks to local models via `homelab-router` |
| `homelab-data-analyst` | `http://127.0.0.1:9902/mcp` | Localhost | Deterministic pandas/numpy CSV analysis + inline PNG charts |
| `homelab-browser` | `http://127.0.0.1:9903/mcp` | Localhost | Headless Playwright Chromium rendering for JS websites |
| `homelab-worktree` | `http://127.0.0.1:9904/mcp` | Localhost | Codex-style isolated git worktrees, test checks, and diffs |

## Adding Everyday Cloud Connectors (Google Calendar, Drive, Gmail, GitHub, Linear)

1. Go to **Admin Panel → Settings → Integrations → `+` (Add Connector)** — Open WebUI `0.14.3` includes a built-in connector catalog for common OAuth 2.1 MCP servers, or you can paste any Streamable HTTP MCP URL.
2. For **Google Calendar / Google Drive / Gmail** (for Manny's coaching call schedule & client Google Sheets):
   - Use a hosted OAuth 2.1 Google Workspace MCP server (or self-host `workspace-mcp` with a personal Google Cloud OAuth client ID/secret stored outside Git in `~/.config/homelab/`).
   - Enable **per-user OAuth 2.1** so Manny authorizes *his own* Google account separately from yours.
3. Click **Access** on each connector to scope which users/assistants can see it (e.g., restrict `homelab-worktree` to **Admin only** so Manny's coaching chat never sees git worktree tools).
4. Note: Because `ENABLE_PERSISTENT_CONFIG=true`, connectors added via the Admin UI persist in `~/.local/share/homelab-open-webui/data/webui.db`, and `./scripts/homelab.sh sync` merges local homelab MCPs by URL without overwriting your saved OAuth connectors.
