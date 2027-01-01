---
name: local-orchestration
description: >-
  Use this skill when a frontier model should plan and coordinate while
  delegating bounded execution, bulk drafting, boilerplate generation, log
  summarization, or parallel code/content review to free local homelab models
  via the homelab-workers MCP server (delegate_local / parallel_local).
---

# Frontier-Plans, Local-Executes Orchestration

Use the `homelab-workers` MCP server (`http://127.0.0.1:9901/mcp`) to offload
bounded subtasks to local hardware via `homelab-router`.

## Choosing Level A vs. Level B

- **Level A (`delegate_local` / `parallel_local`)** — stateless single-shot
  generation. Frontier owns file reads, edits, and tests. Best for code review,
  copywriting, log summarization, and parallel fan-out.
- **Level B (`execute_local_in_worktree`)** — bounded local agent loop
  (`read_file`, `edit_file`, `write_file`, `run_check`) inside an isolated git
  worktree. Returns only the final `git diff` + verification result. Best for
  well-scoped coding tasks with a deterministic `verify_command` (e.g. `pytest`,
  `eval_routing.py`). Frontier reviews the returned diff before applying/merging.

## Role Selection

Call `list_local_roles` if you need to check which local backends are healthy.

| Role | Best For |
| :--- | :--- |
| `homelab/general` | Boilerplate code, unit test drafts, structured extraction, technical summaries |
| `homelab/creative` | Marketing copy, hooks, rewriting, tone/style variations |
| `homelab/review` | Independent second-opinion code review, diff audit, bug hunting |
| `homelab/fast` | Quick classification, JSON formatting, short log triage |

## Plan → Delegate → Verify Protocol

1. **Plan in the frontier model:** Read the relevant files, decide the exact
   architecture and interfaces, and break bulk work into self-contained units.
2. **Delegate bounded subtasks:**
   - Pass every required snippet, type signature, or log excerpt explicitly in
     `context` — local workers have no filesystem or shell access.
   - Specify the exact output format (e.g., "Return only the Python function",
     "Return a bulleted list of bugs with line numbers").
   - Use `parallel_local` when you have 2–4 independent subtasks (e.g., drafting
     multiple modules, reviewing separate diffs, summarizing log chunks).
   - Set `max_tokens` tightly enough for the task (default `2048`).
3. **Verify and apply in the frontier model:**
   - Inspect every returned output for correctness, edge cases, and adherence to
     project conventions before applying edits.
   - Run tests/linters yourself and fix any issues directly.

## When NOT to Delegate

- Multi-step repository exploration where the worker would need tool access.
- Ambiguous architectural decisions or security-sensitive logic.
- Tiny 1–3 line edits where the MCP round-trip costs more latency than editing
  directly.
