#!/usr/bin/env python3
"""Write harness.yaml's prompt and tools from a recording of DB-GPT's first request and the world log of the same
trial: the system prompt as DB-GPT sent it with its database block (rebuilt from the connector's answers,
tools.database_context) replaced by `${DATABASE}`, and the 33 tools exactly as `_build_openai_tools` sent them.

    build_yaml.py <recording.jsonl> <world.jsonl> [--check]

--check compares the file on disk with what it would write (exit 1 on a difference). The texts are DB-GPT's own:
`_react_agent_stream_impl`'s workflow prompt (no file, no knowledge space, a database selected, locale en, no skill),
rendered by jinja2, with `_thinking_native`'s native-calling paragraph appended; the tools are its ToolPack.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))

import tools  # noqa: E402

HEAD = (HERE / "checks" / "harness-head.yaml").read_text("utf-8")


def block(text: str, indent: str = "  ") -> str:
    lines = text.split("\n")
    for ln in lines:
        if ln != ln.rstrip() or "\t" in ln:
            raise SystemExit(f"a prompt line a YAML block can't hold as is: {ln!r}")
    return "\n".join(indent + ln if ln else "" for ln in lines)


def build(rec: str, world_path: str) -> str:
    lines = [json.loads(x) for x in Path(rec).read_text("utf-8").splitlines() if x.strip()]
    first = next(e for e in sorted(lines, key=lambda e: e["seq"]) if e["url_path"].endswith("/chat/completions"))
    b = json.loads(first["req_text"])
    system = b["messages"][0]["content"]
    entries = [json.loads(x) for x in Path(world_path).read_text("utf-8").splitlines() if x.strip()]
    world = tools.WorldLog(entries)
    world.begin(0)
    q = world.questions[0]
    db = next(e for e in entries if e["kind"] == "launcher" and e.get("step") == "datasource")["db"]
    ctx = tools.database_context(world, db)
    if system.count(ctx) != 1:
        raise SystemExit("the database block isn't in the system prompt exactly once")
    prompt = system.replace(ctx, "${DATABASE}")
    if prompt.count("${") != 1:
        raise SystemExit("the prompt holds `${` of its own")
    out = [HEAD.rstrip("\n"), "prompt: |-", block(prompt), "tools:"]
    for t in b["tools"]:
        f = t["function"]
        out.append(f"  {f['name']}:")
        out.append(f"    description: {json.dumps(f['description'], ensure_ascii=False)}")
        out.append(f"    input: {json.dumps(f['parameters'], ensure_ascii=False)}")
    _ = q
    return "\n".join(out) + "\n" + (HERE / "checks" / "harness-tail.yaml").read_text("utf-8")


def main(argv: list[str]) -> int:
    text = build(argv[0], argv[1])
    path = HERE / "harness.yaml"
    if "--check" in argv:
        same = path.exists() and path.read_text("utf-8") == text
        print("harness.yaml is what build_yaml.py writes" if same else "harness.yaml differs from build_yaml.py's")
        return 0 if same else 1
    path.write_text(text, "utf-8")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
