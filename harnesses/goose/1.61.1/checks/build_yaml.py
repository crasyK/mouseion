#!/usr/bin/env python3
"""Write harness.yaml's prompt and tools from the Goose 1.61.1 binary's own first request.

    python3 -I build_yaml.py <recording of scenarios/s1-basic.json> <recording of scenarios/s3-compact.json> [--check]

Reads the first `POST /v1/chat/completions` of the first capture, takes the system message and the tools as sent,
and writes them between the `# BEGIN generated` and `# END generated` lines of ../harness.yaml; takes the
compaction instruction (the last user message of the second capture's compaction request) and writes it as the
`goose-compact` hook's `with.request` (everything else in that file is written by hand). `--check` only compares (exit 1 on a difference). The prompt gets one placeholder appended,
`${GOOSE_HINTS}` (the project hints Goose appends when the task folder has an AGENTS.md or .goosehints; "" without),
and each tool keeps its schema as sent (2020-12, `title`, `format`, `default: null`, `$defs`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "harness.yaml"
BEGIN, END = "# BEGIN generated (checks/build_yaml.py)\n", "# END generated\n"


def q(text: str) -> str:
    """A YAML double-quoted scalar (JSON's escapes are YAML's)."""
    return json.dumps(text, ensure_ascii=False)


def main() -> int:
    rec = Path(sys.argv[1])
    first = next(json.loads(l) for l in rec.read_text().splitlines()
                 if l.strip() and json.loads(l).get("url_path") == "/v1/chat/completions")
    body = json.loads(first["req_text"])
    system = body["messages"][0]
    assert system["role"] == "system"
    prompt = system["content"]
    assert "${" not in prompt and "$${" not in prompt, "the prompt holds a placeholder-like text"
    lines = [f"prompt: {q(prompt + '${GOOSE_HINTS}')}\n", "tools:\n"]
    for t in body["tools"]:
        f = t["function"]
        assert t["type"] == "function" and f.get("strict") is False and set(f) == {"name", "description", "parameters", "strict"}
        lines.append(f"  {f['name']}:\n")
        lines.append(f"    description: {q(f['description'])}\n")
        lines.append(f"    input: {json.dumps(f['parameters'], ensure_ascii=False)}\n")
    gen = "".join(lines)
    compact = [json.loads(json.loads(l)["req_text"]) for l in Path(sys.argv[2]).read_text().splitlines()
               if l.strip() and json.loads(l).get("url_path") == "/v1/chat/completions"]
    request = next(b["messages"][-1]["content"] for b in compact
                   if b["messages"][-1]["content"].startswith("This conversation is being compacted"))
    assert "${" not in request
    text = HARNESS.read_text()
    a, b = text.index(BEGIN) + len(BEGIN), text.index(END)
    marker = "            request: "
    r0 = text.index(marker) + len(marker)
    r1 = text.index("}}\n", r0)
    new = text[:a] + gen + text[b:r0] + q(request) + text[r1:]
    if "--check" in sys.argv:
        same = new == text
        print(f"harness.yaml prompt, tools and compaction request {'match' if same else 'DIFFER from'} the binary's")
        return 0 if same else 1
    HARNESS.write_text(new)
    print(f"wrote {len(body['tools'])} tools, a {len(prompt)}-character prompt and a {len(request)}-character compaction request into {HARNESS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
