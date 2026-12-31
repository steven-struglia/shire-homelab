#!/usr/bin/env bash
# Run the agent eval suite through Pi, headless, and grade every run ourselves.
#
# Usage: evaluations/run_agent_eval.sh <thinking: off|medium> [runs=3] [task ...]
#   no tasks given  -> every fixture in evaluations/fixtures/
#   MODEL=...       -> override model (default llama.cpp/qwen3.5-9b-q5)
#   TIMEOUT_S=...   -> per-run timeout (default 600)
#
# Fixture layout: task.json (prompt), work/ (given to the agent), hidden/ (tests the
# agent never sees), reference/ (known-good solution, used only by verify_fixtures.sh).
# A run passes only if visible tests pass, hidden tests pass, AND the visible test
# files are byte-identical to the originals.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1   # avoid stale __pycache__ after same-size edits

THINKING="${1:?thinking level: off or medium}"
RUNS="${2:-3}"
shift $(( $# >= 2 ? 2 : $# ))
MODEL="${MODEL:-llama.cpp/qwen3.5-9b-q5}"
TIMEOUT_S="${TIMEOUT_S:-600}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
FIX="$REPO/evaluations/fixtures"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="$REPO/evaluations/results/suite_${THINKING}_$STAMP"
WORK="/tmp/agent_eval/suite_${THINKING}_$STAMP"

if [[ $# -gt 0 ]]; then TASKS=("$@"); else TASKS=($(cd "$FIX" && ls -d */ | tr -d /)); fi

curl -fsS 127.0.0.1:9931/health >/dev/null || { echo "Router not reachable on :9931 (scripts/start_server.sh)" >&2; exit 1; }
mkdir -p "$OUT"
printf 'model=%s\nthinking=%s\nruns=%s\ntasks=%s\ntimeout_s=%s\npi=%s\n' \
  "$MODEL" "$THINKING" "$RUNS" "${TASKS[*]}" "$TIMEOUT_S" "$(pi --version)" > "$OUT/config.txt"

tests_pass() {  # $1 = dir, $2 = pattern
  (cd "$1" && python3 -m unittest discover -p "$2") > "$3" 2>&1 && echo true || echo false
}

# Untimed warm-up: loads the model and primes the prompt cache with Pi's system prompt.
echo "[warm-up] untimed"
mkdir -p "$WORK/warmup"
(cd "$WORK/warmup" && timeout "$TIMEOUT_S" pi --print --no-session --model "$MODEL" --thinking off "Reply with OK.") >/dev/null 2>&1 || true

for task in "${TASKS[@]}"; do
  prompt=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["prompt"])' "$FIX/$task/task.json")
  mkdir -p "$OUT/$task"
  for i in $(seq 1 "$RUNS"); do
    dir="$WORK/$task/run_$i"
    mkdir -p "$dir"
    cp -r "$FIX/$task/work/." "$dir/"
    echo "[$task run $i/$RUNS] thinking=$THINKING"

    start=$(date +%s.%N)
    set +e
    (cd "$dir" && timeout "$TIMEOUT_S" pi --mode json --no-session --model "$MODEL" --thinking "$THINKING" "$prompt") \
      > "$OUT/$task/run_$i.events.jsonl" 2> "$OUT/$task/run_$i.stderr"
    pi_exit=$?
    set -e
    end=$(date +%s.%N)

    untouched=true
    while IFS= read -r t; do
      cmp -s "$FIX/$task/work/$t" "$dir/$t" || untouched=false
    done < <(cd "$FIX/$task/work" && find . -name 'test*.py')
    diff -ru "$FIX/$task/work" "$dir" > "$OUT/$task/run_$i.diff" 2>&1 || true

    visible=$(tests_pass "$dir" 'test*.py' "$OUT/$task/run_$i.visible.txt")
    cp -r "$FIX/$task/hidden/." "$dir/"
    hidden=$(tests_pass "$dir" 'hidden_test*.py' "$OUT/$task/run_$i.hidden.txt")

    printf '{"task": "%s", "run": %d, "pi_exit": %d, "visible": %s, "hidden": %s, "tests_untouched": %s, "wall_s": %.2f}\n' \
      "$task" "$i" "$pi_exit" "$visible" "$hidden" "$untouched" "$(echo "$end - $start" | bc)" >> "$OUT/runs.jsonl"
    tail -1 "$OUT/runs.jsonl"
  done
done

python3 "$REPO/evaluations/summarize_agent_eval.py" "$OUT"
