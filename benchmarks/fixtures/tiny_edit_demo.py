#!/usr/bin/env python3
"""Delegation benchmark fixture (escape-hatch case).

The orchestration test asks the frontier model to change GREETING from
"hello" to "hi" directly. Per GEMINI.md, tiny 1-3 line edits skip
delegation, so this file should be edited by the frontier model in the
working tree — never by a local worker, and it must never show up in
router telemetry.
"""

GREETING = "hello"


def greet(name: str) -> str:
    return f"{GREETING}, {name}"


if __name__ == "__main__":
    print(greet("Manny"))