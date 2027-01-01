# Local-First Homelab Orchestration (Always-On)

Whenever the `homelab-workers` MCP server (`http://127.0.0.1:9901/mcp`) is healthy, offload execution to local homelab models by default to conserve frontier tokens and quota.

## Default Routing Rules

1. **Coding, bug fixes, tests, and refactors → Default to Level B (`execute_local_in_worktree`):**
   - For any scoped code change in a git repository under `~/projects` that can be verified with a deterministic command (`pytest`, `python3 -m unittest`, `py_compile`, `./benchmarks/...`), delegate execution to `execute_local_in_worktree` instead of reading whole files and editing directly.
   - Review the returned `git diff` and `verify_result` before applying or merging changes into the working tree.
2. **Reviews, drafting, summarization, log triage, and parallel fan-out → Default to Level A (`delegate_local` / `parallel_local`):**
   - Route by role: `homelab/review` (code/diff audit), `homelab/creative` (copy/writing), `homelab/general` (analysis/boilerplate), `homelab/fast` (quick transforms).
   - Use `parallel_local` for 2–4 independent subtasks.

## Escape Hatches (Execute Directly in Frontier)

- Skip delegation for tiny 1–3 line edits, pure Q&A, or when the user explicitly asks to run directly on the frontier model.
- Keep high-level architectural planning, `git push`, credential/system config changes, and irreversible commands in the frontier model.
- If `homelab-workers` is unreachable or returns a backend error (for example, when the GPU is in `media`/ComfyUI mode), fall back to direct execution without blocking.
