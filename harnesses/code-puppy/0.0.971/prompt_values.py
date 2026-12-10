"""Code Puppy 0.0.971's host values in its system prompts (Fausth 0.7.2 §2.1), taken from a prompt or computed.

- `AGENT_ID6`: the first 6 characters of a fresh uuid4 (BaseAgent.__init__), per agent instance: the main agent's in
  "Your ID is `code-puppy-<id>`", each sub-agent's in "Your ID is `<name>-<id>`".
- `PUPPY_RULES` (main agent only): a newline + load_puppy_rules() when there is any (agents/_builder.py
  _assemble_instructions appends f"\\n{puppy_rules}"), else "": the global ~/.code_puppy AGENTS.md and the project's
  (.code_puppy/AGENTS.md, else ./AGENTS.md; four spellings each), each cut at 10,000 characters with a notice
  (agents/_rules.py), joined with a blank line. It follows the authored prompt, which ends "...as possible." and a
  newline. Sub-agents get no rules (checked: s07-agentsmd).
- `SUBAGENT_DEPTH`, `SUBAGENT_CHAIN` (sub-agents): tools/subagent_invocation.py _subagent_identity_prompt.
- `HOME` (agent-creator only): its prompt names the agents directory, ~/.code_puppy/agents, as an absolute path.

Ported from Code Puppy 0.0.971 (MIT License, Copyright (c) 2025 Mike Pfaffenberger).
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from fausth.harness import fill_text

ANCHOR = "Be as agentic as possible.\n"          # the authored prompt's last line (agency `extreme`, headless)
SKILLS = "\n\nWhen the user's question or task relates to a skill listed above"
MAIN_ID = re.compile(r"Your ID is `code-puppy-([0-9a-f]{6})`\. Use this")
AGENTS_DIR = re.compile(r"Save to the agents directory: `(/[^`]*)/\.code_puppy/agents`")  # agent-creator: ${HOME}
DEPTH_LINE = re.compile(r"Your nesting depth is\n(\d+) \(main agent = 0\)\. Invocation chain: (.*)\.\n")
RULE_FILES = ("AGENTS.md", "AGENT.md", "agents.md", "agent.md")
MAX_CHARS = 10_000


def fill(template: str, values: dict[str, str]) -> str:
    return fill_text(template, lambda n: values[n])


def _esc(text: str) -> str:
    return text.replace("${", "$${")


def main_values(prompt: str) -> dict[str, str]:
    a = prompt.index(ANCHOR) + len(ANCHOR)
    b = prompt.index(SKILLS, a)
    m = MAIN_ID.search(prompt)
    if not m:
        raise ValueError("no main-agent id in the prompt")
    return {"AGENT_ID6": m.group(1), "PUPPY_RULES": prompt[a:b]}


def main_template(prompt: str, v: dict[str, str]) -> str:
    a = prompt.index(ANCHOR) + len(ANCHOR)
    rest = prompt[a + len(v["PUPPY_RULES"]):]
    m = MAIN_ID.search(rest)
    assert m
    rest = _esc(rest[:m.start(1)]) + "${AGENT_ID6}" + _esc(rest[m.end(1):])
    return _esc(prompt[:a]) + "${PUPPY_RULES}" + rest


def sub_values(prompt: str, name: str) -> dict[str, str]:
    m = re.search(rf"Your ID is `{re.escape(name)}-([0-9a-f]{{6}})`\. Use this", prompt)
    d = DEPTH_LINE.search(prompt)
    if not m or not d:
        raise ValueError(f"no id or depth line for {name}")
    v = {"AGENT_ID6": m.group(1), "SUBAGENT_DEPTH": d.group(1), "SUBAGENT_CHAIN": d.group(2)}
    h = AGENTS_DIR.search(prompt)
    if h:
        v["HOME"] = h.group(1)
    return v


def sub_template(prompt: str, name: str, v: dict[str, str]) -> str:
    m = re.search(rf"Your ID is `{re.escape(name)}-([0-9a-f]{{6}})`\. Use this", prompt)
    d = DEPTH_LINE.search(prompt)
    assert m and d and m.end() < d.start()
    out = (_esc(prompt[:m.start(1)]) + "${AGENT_ID6}" + _esc(prompt[m.end(1):d.start(1)]) + "${SUBAGENT_DEPTH}"
           + _esc(prompt[d.end(1):d.start(2)]) + "${SUBAGENT_CHAIN}" + _esc(prompt[d.end(2):]))
    if "HOME" in v:
        out = out.replace(f"Save to the agents directory: `{_esc(v['HOME'])}/.code_puppy/agents`",
                          "Save to the agents directory: `${HOME}/.code_puppy/agents`")
    return out


# ---------------------------------------------------------------- computed (live)

def _read_rules(p: Path) -> str | None:
    try:
        raw = p.read_bytes()
    except OSError:
        return None
    for bom, codec in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(bom):
            try:
                return raw.decode(codec).lstrip("﻿")
            except UnicodeDecodeError:
                break
    return raw.decode("utf-8", errors="replace")


def _truncate(content: str, source: str) -> str:
    n = len(content)
    if n <= MAX_CHARS:
        return content
    return content[:MAX_CHARS] + (
        f"\n\n--- AGENTS.md truncated ---\nThe {source} content was truncated: original was {n:,} chars, "
        f"{n - MAX_CHARS:,} chars dropped. Please tell the user to trim {source} below {MAX_CHARS:,} characters so "
        f"the full rules can take effect (or raise the cap via `/set agents_md_max_chars=<int>`).\n"
        f"--- end truncation notice ---")


def puppy_rules(home: str, cwd: str) -> str:
    """load_puppy_rules() as `PUPPY_RULES` (the global notice's friendly path is approximated with ~)."""
    found: list[str] = []
    gfile = None
    for n in RULE_FILES:
        p = Path(home) / ".code_puppy" / n
        if p.exists() and (t := _read_rules(p)) is not None:
            found.append(_truncate(t, f"global ~/.code_puppy/{n}"))
            gfile = p
            break

    def same(p: Path) -> bool:
        try:
            return gfile is not None and os.path.samefile(p, gfile)
        except OSError:
            return False

    proj = None
    if (Path(cwd) / ".code_puppy").is_dir():
        for n in RULE_FILES:
            p = Path(cwd) / ".code_puppy" / n
            if p.exists() and not same(p) and (t := _read_rules(p)) is not None:
                proj = _truncate(t, f"project .code_puppy/{n}")
                break
    if proj is None:
        for n in RULE_FILES:
            p = Path(cwd) / n
            if p.exists() and not same(p) and (t := _read_rules(p)) is not None:
                proj = _truncate(t, f"project {n}")
                break
    rules = [r for r in (*found, proj) if r]
    return "\n" + "\n\n".join(rules) if rules else ""
