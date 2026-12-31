#!/usr/bin/env bash
# Sanity-check every fixture: the starting state must FAIL its visible tests, and the
# reference solution must PASS both visible and hidden tests. Run after editing fixtures.
# Usage: evaluations/verify_fixtures.sh
set -uo pipefail
# Same-second, same-size edits can make Python reuse stale __pycache__ bytecode
# (validity check is source mtime in whole seconds + size). Never write bytecode.
export PYTHONDONTWRITEBYTECODE=1

FIX="$(cd "$(dirname "$0")" && pwd)/fixtures"
ok=1

run_tests() {  # $1 = dir, $2 = pattern -> prints "pass"/"fail"
  (cd "$1" && python3 -m unittest discover -p "$2" >/dev/null 2>&1) && echo pass || echo fail
}

printf '%-22s %-16s %-18s %-18s\n' task start/visible reference/visible reference/hidden
for task in "$FIX"/*/; do
  name=$(basename "$task")
  [[ -f "$task/task.json" ]] || continue
  tmp=$(mktemp -d)
  cp -r "$task/work/." "$tmp/"
  start=$(run_tests "$tmp" 'test*.py')
  cp -r "$task/reference/." "$tmp/"
  cp -r "$task/hidden/." "$tmp/"
  ref_vis=$(run_tests "$tmp" 'test*.py')
  ref_hid=$(run_tests "$tmp" 'hidden_test*.py')
  rm -rf "$tmp"
  printf '%-22s %-16s %-18s %-18s\n' "$name" "$start" "$ref_vis" "$ref_hid"
  [[ $start == fail && $ref_vis == pass && $ref_hid == pass ]] || ok=0
done

if [[ $ok == 1 ]]; then echo "ALL FIXTURES OK"; else echo "FIXTURE PROBLEM (want: fail / pass / pass)"; exit 1; fi
