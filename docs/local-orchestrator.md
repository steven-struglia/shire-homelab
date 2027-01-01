# Local orchestrator: v0 design

**Goal:** Keep one Codex conversation for planning and teaching. Hand small, bounded jobs to fresh local Qwen sessions. For CS336, the default is that the learner writes the solution; the worker gathers evidence and suggests the next experiment.

```text
Codex writes a brief → dispatcher runs a named check → Qwen explains the result
                                            dispatcher returns evidence + summary → Codex
```

## Task brief: what Codex supplies

```json
{
  "version": 1,
  "task_id": "cs336-bpe-001",
  "workspace": "evaluations/fixtures/cs336_bpe/work",
  "objective": "Explain the first failing check and suggest one diagnostic. Do not provide a solution patch.",
  "profile": "diagnose",
  "check": "fixture_visible_tests"
}
```

- `workspace` must resolve inside an approved root. For the first run, allow only the chosen fixture's `work/` directory, not the fixture's hidden tests or reference solution.
- `profile: diagnose` means no worker write tools and no shell tool. The worker can inspect bounded evidence from the workspace. For the first smoke test, it can work from test output and explicitly supplied snippets alone, with no tools at all.
- `check` is a recipe ID, not a shell command from the planner or worker. The dispatcher owns its argument list, working directory, output cap, and timeout. Run trusted tests on a disposable copy; test code itself can have side effects, and a copy is not an OS sandbox.
- The model is dispatcher configuration, not a choice the worker can make. Pin the local endpoint and model; fail explicitly if either is unavailable. One worker, one attempt, no automatic fallback.

## Result: what comes back to Codex

Illustrative `result.json` (not an actual run):

```json
{
  "version": 1,
  "task_id": "cs336-bpe-001",
  "status": "completed",
  "check": {"id": "fixture_visible_tests", "exit_code": 1, "log": "check.log"},
  "usage": {"wall_s": 8.2, "local_output_tokens": 140},
  "worker_report": {
    "summary": "The first failure is in the merge-order test.",
    "evidence": ["check.log:12-19"],
    "next_diagnostic": "Print the pair counts just before the first merge."
  }
}
```

The **dispatcher** records status, check exit code, timing, and usage when available. **Qwen** supplies only the interpretation; its claims are not verification. `completed` means a valid report came back, not that tests passed. A nonzero check exit is normal evidence for a diagnosis task. A check that could not run, an unavailable model, a timeout, or a malformed report produces `status: blocked` with a reason and any evidence already recorded. Keep the full output local; send Codex the small result and bring in log excerpts only as needed.

## First milestone

Use one CS336 fixture to verify three things: a failing test can still yield a completed diagnosis; a stopped local server yields a blocked result rather than a cloud call; and the source workspace stays unchanged. Record the model, check, elapsed time, and whether the summary actually helped. Only then consider a separate opt-in profile that can edit a disposable workspace.

**Design choice for v0:** a command-line dispatcher with a testable input/output contract, before a Pi extension. Pi integration can be a thin wrapper once the handoff works.
