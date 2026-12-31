#!/usr/bin/env python3
"""Break down the token cost of one captured Pi -> llama.cpp chat request.

Uses the router's own chat template (/apply-template) and tokenizer (/tokenize),
so counts are exact for this model, including template-added text.

  total         = rendered prompt with tools
  tools         = total - rendered prompt without tools   (definitions + template's tool-calling instructions)
  system prompt = raw system message, split into sections
  user          = raw user message(s)

Usage: tools/analyze_pi_request.py <capture.json> [...]
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

ROUTER = "http://127.0.0.1:9930"
KEY = (Path.home() / ".config/homelab/llama-api-key").read_text().strip()


def post(path, payload):
    req = urllib.request.Request(ROUTER + path, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def ntok(model, text):
    return len(post("/tokenize", {"model": model, "content": text})["tokens"]) if text else 0


def rendered(model, messages, tools=None):
    payload = {"model": model, "messages": messages}
    if tools:
        payload["tools"] = tools
    return ntok(model, post("/apply-template", payload)["prompt"])


def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") for part in content or [] if isinstance(part, dict))


def sections(system):
    """Split on markdown headings and top-level XML-ish tags so we can see what is big."""
    parts, label, buf = [], "(preamble)", []
    for line in system.splitlines(keepends=True):
        if re.match(r"^(#{1,3} |<[a-zA-Z_]+[ >])", line):
            if buf:
                parts.append((label, "".join(buf)))
            label, buf = line.strip()[:60], [line]
        else:
            buf.append(line)
    if buf:
        parts.append((label, "".join(buf)))
    return parts


def analyze(path):
    rec = json.loads(Path(path).read_text())
    body = rec["body"]
    model = body["model"]
    messages = [{"role": m["role"], "content": text_of(m.get("content"))} for m in body["messages"]]
    tools = body.get("tools") or []

    total = rendered(model, messages, tools)
    no_tools = rendered(model, messages)
    system = "\n".join(m["content"] for m in messages if m["role"] in ("system", "developer"))
    user = "\n".join(m["content"] for m in messages if m["role"] == "user")

    print(f"\n== {path}")
    print(f"model={model}  messages={[m['role'] for m in messages]}  tools={len(tools)}")
    params = {k: v for k, v in body.items() if k not in ("messages", "tools", "model")}
    print(f"request params: {json.dumps(params)}")
    print(f"\n{'component':<44} {'tokens':>7} {'share':>6}")
    rows = [("TOTAL rendered prompt", total),
            ("tools (definitions + template instructions)", total - no_tools),
            ("system prompt (raw)", ntok(model, system)),
            ("user message(s) (raw)", ntok(model, user))]
    rows.append(("template overhead (remainder)", total - sum(r[1] for r in rows[1:])))
    for name, n in rows:
        print(f"{name:<44} {n:>7} {n / total:>6.1%}")

    print("\nper tool (raw JSON schema tokens):")
    for t in tools:
        fn = t.get("function", t)
        print(f"  {fn.get('name', '?'):<20} {ntok(model, json.dumps(t)):>6}")

    print("\nsystem prompt sections:")
    for label, text in sections(system):
        print(f"  {ntok(model, text):>6}  {label}")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        analyze(p)
