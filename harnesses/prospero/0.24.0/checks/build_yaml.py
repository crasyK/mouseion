#!/usr/bin/env python3
"""Writes ../harness.yaml from what Prospero 0.24.0 itself sent (research/prospero-versions/: the system prompt of a
session in /app with an AGENTS.md there, and the tool list, both from a request the real binary made against a
scripted endpoint, checks/README.md). The host values are put back as placeholders; the rest is Prospero's text,
byte for byte. Run from anywhere: python3 -I build_yaml.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
RESEARCH = ENTRY.parents[2] / "research" / "prospero-versions"

HEAD = """\
# Prospero 0.24.0 (github.com/skeeto/prospero, tag v0.24.0, commit 9a6106a22ee4a708ea6bbc6b0d0647b731327db7; release
# asset prospero-0.24.0-linux-x86_64.tar.gz, sha256 89ffa830d6a3fb7966ed9083ce7e9e25994b19c636eceaf5fd59d61edfe993a0),
# as `prospero run PROMPT` runs it: one turn, no window, an OpenAI-compatible endpoint ([endpoint] kind openai).
# Prospero is public domain (The Unlicense); its texts below are copied from what the binary sent (checks/build_yaml.py).
#
# How the file maps (NOTES.md has the gap table):
# - prompt: systemprompt() + the prefix's sections (engine.cpp sessprefix: temporary files, skills, instructions,
#   memory). Host values: the working directory, the session's scratch directory, the project's memory directory,
#   the user's home (for ~/.config/prospero/AGENTS.md) and the instructions found (AGENTS.md/CLAUDE.md, a paragraph
#   block). MEMORY.md is always empty here: every trial starts with a fresh state directory.
# - tools: the 17 a session without a role gets on an OpenAI-compatible endpoint, in Prospero's order.
# - Arguments: Prospero sends the model's own text back when it is a JSON object (`as_sent`), else its repair of it
#   (a `pre_check` modify with the repaired text), and checks them with its own validator (`pre_check` reject with
#   its wording; check_arguments none): gaps 3 and 4.
# - Nudges (engine.cpp finalstep, toolsdone, todonudge, todoremind): the `stop` hook `nudge` (length, empty,
#   announced work, unfinished todo list) and the `pre_request` hooks `pre1`..`pre6` (the repeat guard's nudge, the
#   todo reminder, and the notices Prospero delivers before a request): user messages of their own, unwrapped (gap 5).
# - The repeat guard (the same calls five times in a row are not run): the `pre_check` hook `guard` (gap 6).
"""

TAIL = """\
check_arguments: none
argument_text: as_sent
texts:
  unknown_tool: "{host}"
  tool_error: "{error}"
host_values: [SCRATCH, MEMDIR, INSTRUCTIONS]
handlers:
  prospero_guard:
    description: >-
      The repeat guard (engine.cpp finalstep): when this reply's set of calls is the same as the last four replies'
      (callsethash over name and repaired arguments), each call is answered `reject` with Prospero's text and none
      runs; otherwise `allow`.
  prospero_repair:
    description: >-
      Prospero's argument repair (provider.cpp repairargs, wireargs): arguments that aren't a JSON object (empty, a
      string holding an object, raw control characters, one bracket missing or extra at the end) are answered
      `modify` with the repaired object, or {} when it can't be repaired, `shown: modified` with the text Prospero
      sends back; a JSON object is `allow`.
  prospero_args:
    description: >-
      Prospero's argument check (tools.cpp parseargs, argserror): `reject` with "Invalid arguments for tool ..." and
      at most five issues when the arguments don't pass; `allow` otherwise.
  prospero_stop:
    description: >-
      finalstep's branch for a reply without calls: cut at the length limit, empty, announcing work it didn't do, or
      leaving todo items undone is answered `continue` with Prospero's nudge (unwrapped, "(automatic reminder n/cap)"
      appended); past a nudge's cap, or with nothing to say, `allow` (the turn, and `prospero run`, ends).
  prospero_pre:
    description: >-
      What Prospero adds as user messages before a request: after a step's calls, the repeat guard's nudge and the
      todo reminder (toolsdone, todoremind); then the notices it delivers (deliver: a background job's end, a
      memory index change, instructions found, a shell change), one per hook in order; `allow` when there is none
      left for this slot.
hooks:
  - id: guard
    on: pre_check
    run: prospero_guard
  - id: repair
    on: pre_check
    run: prospero_repair
  - id: args
    on: pre_check
    run: prospero_args
  - id: nudge
    on: stop
    run: prospero_stop
"""


def prompt_template(text: str) -> str:
    """The captured prompt (session in /app, sid in the scratch path, AGENTS.md in /app) with its values replaced."""
    scratch = re.search(r"in (/tmp/prospero-\d+/\d{8}-\d{6}-[0-9a-f]{4}), which is this session's own", text).group(1)
    out = text.replace(scratch, "${SCRATCH}")
    out = out.replace("/root/.local/state/prospero/memory/-app", "${MEMDIR}")
    out = out.replace("/root/.config/prospero/AGENTS.md", "${HOME}/.config/prospero/AGENTS.md")
    out = out.replace("\nWorking directory: /app\n", "\nWorking directory: ${CWD}\n")
    instr = "\n\n## /app/AGENTS.md\n\nUse tabs."
    head = ("\n\n# Instructions\n\nThe user and the project gave these instructions. Follow them; where they "
            "disagree, a file in a deeper directory wins over those above it.")
    assert head + instr + "\n\n# Memory" in out
    out = out.replace(head + instr, "\n\n${if INSTRUCTIONS}\n" + head[2:] + "${INSTRUCTIONS}\n${end}")
    assert "/app" not in out and "/root" not in out, out
    return out


def yaml_str(s: str, indent: int) -> str:
    """A YAML double-quoted scalar: JSON's escapes are YAML's."""
    return json.dumps(s, ensure_ascii=False)


def main() -> int:
    prompt = prompt_template((RESEARCH / "system-prompt-0.24.0.txt").read_text())
    tools = json.loads((RESEARCH / "tools-0.24.0.json").read_text())
    lines = [HEAD, "spec: harness/0.7.7", "name: prospero-0.24.0", "prompt: " + yaml_str(prompt, 0), "tools:"]
    for t in tools:
        f = t["function"]
        assert t["type"] == "function" and list(f) == ["name", "description", "parameters"], f.keys()
        lines.append(f"  {f['name']}:")
        lines.append("    description: " + yaml_str(f["description"], 4))
        lines.append("    input: " + json.dumps(f["parameters"], ensure_ascii=False))
    pre = ["  - id: pre%d\n    on: pre_request\n    run: prospero_pre\n    with: {slot: \"%d\"}" % (k, k)
           for k in range(1, 7)]
    text = "\n".join(lines) + "\n" + TAIL + "\n".join(pre) + "\n"
    if "--check" in sys.argv:
        same = (ENTRY / "harness.yaml").read_text() == text
        print("harness.yaml is what build_yaml.py writes" if same else "harness.yaml differs from build_yaml.py's")
        return 0 if same else 1
    (ENTRY / "harness.yaml").write_text(text)
    print(f"wrote {ENTRY / 'harness.yaml'}: {len(tools)} tools, prompt {len(prompt)} chars")
    return 0


if __name__ == "__main__":
    sys.exit(main())
