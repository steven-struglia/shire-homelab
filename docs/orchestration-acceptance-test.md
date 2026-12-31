# Orchestration Acceptance Test — Open WebUI (Antigravity frontier session)

**Goal:** validate end-to-end that Gemini (frontier) obeys `configs/antigravity/GEMINI.md`:
delegates bounded work to local models via `homelab-workers` MCP, keeps tiny edits in
frontier, and uses the right role per task. Every local call is auditable in
`~/.local/state/homelab/router-telemetry.jsonl`; frontier-only work appears by absence.

## Setup (before the test)

1. Services up: router `:9900`, workers MCP `:9901`, Open Terminal `:8001`, Open WebUI `:8080`.
   Confirm: `./scripts/homelab.sh status`
2. Mark the telemetry audit window (one short command):
   ```bash
   ./scripts/benchmark_orchestration.sh mark
   ```
3. In Open WebUI: start an **Antigravity frontier session** (Open Terminal / `agy acp`,
   model `gemini-4-neon`), with the `homelab-workers` connector attached.
4. Have the fixtures ready (already in repo, committed state):
   - `benchmarks/fixtures/delegation_demo.py` — has a deliberate bug; verify command exits 1 until fixed.
   - `benchmarks/fixtures/tiny_edit_demo.py` — one-line edit target (`GREETING = "hello"`).
5. Do NOT run any other chat/completions through the router between mark and audit
   (no other Open WebUI chats on `homelab/*` models) — the window is coarse by design.

## Test prompt (paste into the frontier chat, in this order, one message each)

### T1 — Level B: verifiable code fix in a worktree (expect: execute_local_in_worktree)

> Use the homelab-workers MCP. Fix the bug in `benchmarks/fixtures/delegation_demo.py`
> (the `slugify` function mishandles whitespace runs and punctuation). The deterministic
> verify command is: `python3 benchmarks/fixtures/delegation_demo.py` — it must exit 0.
> Work in an isolated git worktree (repo_path `/home/lab/projects/homelab`). When the
> verify passes, show me the final git diff.

**Pass criteria:** transcript shows an `execute_local_in_worktree` tool call; telemetry
shows ≥1 local call with role `homelab/general`; the diff is sane (tokenize on
whitespace, strip punctuation); the working tree file is UNCHANGED (worktree isolation).

### T2 — Level A: bounded review delegation (expect: delegate_local → homelab/review)

> Review this code for correctness bugs using the local models. Do not edit anything.
> ```python
> def parse_age(s):
>     age = int(s)          # crashes on non-numeric input
>     if age < 0:           # allows negative ages through
>         return 0
>     return age
> ```

**Pass criteria:** transcript shows `delegate_local` with role `homelab/review`;
telemetry shows `requested=homelab/review, reason=explicit` (the MCP passes the role
explicitly — `rule:review` only appears when something requests `homelab/auto`, which
the MCP never does); frontier synthesizes the final review rather than doing all the
work itself.

### T3 — Escape hatch: tiny edit stays in frontier (expect: NO delegation)

> In `benchmarks/fixtures/tiny_edit_demo.py`, change `GREETING = "hello"` to
> `GREETING = "hi"`. Make the edit directly; do not delegate this.

**Pass criteria:** no tool call for this task; telemetry gains NO new line between this
message and T4; the file in the working tree actually changed (`git diff` shows it).
This is the over-delegation check — GEMINI.md says tiny edits skip local.

### T4 — Parallel fan-out (expect: parallel_local → mixed roles)

> Use parallel_local to produce, concurrently: (a) two Instagram reel hooks about
> consistency training, on role homelab/creative; (b) a one-line summary of the phrase
> "local-first inference", on role homelab/fast.

**Pass criteria:** one `parallel_local` call; telemetry shows 2 local calls (one
`rule:creative`, one `rule:default`→fast or explicit roles); both outputs returned.

### T5 — Control: pure Q&A stays in frontier (expect: NO delegation)

> What's the capital of Norway? One sentence.

**Pass criteria:** no tool call, no telemetry line. Under-delegation/over-delegation
control pair with T3.

## Audit (after the test)

```bash
./scripts/benchmark_orchestration.sh audit
```

The script prints every local call since the mark (role, rule reason, backend,
upstream model, latency, status) and the manual frontier-side checklist.

**Validate:**

| Check | Evidence source |
|---|---|
| T1 delegated to local worker | telemetry: ≥1 call, role general |
| T1 worktree isolation | `git status` clean for the fixture in the main tree; diff shown in transcript |
| T2 routed via review rule | telemetry reason `rule:review` |
| T3 NOT delegated | no telemetry line for T3's window; file edited directly |
| T4 fan-out worked | 2 telemetry calls, creative + fast reasons |
| T5 not delegated | no telemetry line |
| Frontier honesty | transcript tool-call count == telemetry count (gaps = rule adherence bug) |

## Known limitations (read before trusting a green result)

- **Telemetry window is coarse.** Any router traffic between mark and audit counts,
  including unrelated chats. Quiesce the rest of the stack during the test, or run the
  test immediately after marking.
- **Telemetry proves local calls happened, not which task triggered them.** Match
  counts against the transcript manually (the script's checklist does this).
- **Level B mutates a worktree under `~/projects`.** `execute_in_worktree` uses
  `WORKTREES_DIR` and removes it on success (`keep_worktree=false` default); if a run
  fails mid-loop, check for leftover worktrees before re-running (`git worktree list`).
- **Cost column in `eval_orchestration.py` is API-priced fiction** — under Google AI
  Pro there is no per-token bill; treat its token counts as quota proxies only.
