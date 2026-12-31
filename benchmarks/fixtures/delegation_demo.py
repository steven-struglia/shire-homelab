#!/usr/bin/env python3
"""Delegation benchmark fixture (Level B / execute_local_in_worktree).

This file contains a DELIBERATE bug in slugify(): it tokenizes on single
spaces instead of whitespace runs and does not strip punctuation. Running
this file exits 1 until the bug is fixed.

Used as the target of the orchestration acceptance test:
  verify_command: python3 benchmarks/fixtures/delegation_demo.py
"""
import sys


def slugify(text: str) -> str:
    # BUG (do not fix by special-casing the test inputs): should split on
    # arbitrary whitespace runs, strip surrounding punctuation per word,
    # and join with single hyphens.
    words = text.split(" ")
    return "-".join(words)


def _check() -> int:
    cases = [
        ("  Hello,   World!  ", "hello-world"),
        ("Homelab Router", "homelab-router"),
        ("  Qwen4 local model  ", "qwen4-local-model"),
    ]
    for src, want in cases:
        got = slugify(src)
        if got != want:
            print(f"FAIL: slugify({src!r}) = {got!r}, want {want!r}")
            return 1
    print("PASS delegation_demo")
    return 0


if __name__ == "__main__":
    sys.exit(_check())