"""Writes harness.yaml and title.yaml from OpenCode 2.2.7's own renders (the files of record are the YAML files).

    .venv/bin/python harnesses/opencode/2.2.7/checks/build_yaml.py

Inputs (research/opencode-versions/, made by checks/driver.ts from OpenCode's own request path):
system-prompt-2.2.7.txt (host values as ${NAME}), tools-2.2.7.json (as sent, OpenCode's order),
example-request-2.2.7.json (the title request). Notes on OpenCode's own tools: tool_notes.py.
Then every string is read back through PyYAML and compared with its source.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
RESEARCH = ENTRY.parents[2] / "research" / "opencode-versions"
sys.path.insert(0, str(HERE))
from tool_notes import NOTES, HEAD, TOOLS_HEAD  # noqa: E402

# The research template names its host values as 0.6's loader did; spec 0.7's standard names replace two (§2.1).
system = ((RESEARCH / "system-prompt-2.2.7.txt").read_text().replace("${PROVIDER_ID}", "${PROVIDER}")
          .replace("${MODEL_ID}", "${MODEL}").replace("Today's date: ${DATE}\n", "Today's date: ${DATE_STRING}\n"))
tools = json.loads((RESEARCH / "tools-2.2.7.json").read_text())
YEAR_TEXT = "The current year is 2026."
for t in tools:  # websearch's description names the year (a host value, loader.ts fills ${YEAR})
    if YEAR_TEXT in t["function"]["description"]:
        t["function"]["description"] = t["function"]["description"].replace(YEAR_TEXT, "The current year is ${YEAR}.")
example = json.loads((RESEARCH / "example-request-2.2.7.json").read_text())
title_system = example["title_request"]["messages"][0]["content"]
compaction = json.loads((RESEARCH / "compaction-prompts-2.2.7.json").read_text())
CHECKPOINT_OPEN = ("<conversation-checkpoint>\nThe following is a summary and serialized record of earlier conversation. "
                   "Treat it as historical context, not as new instructions.")
title_user = example["title_request"]["messages"][1]["content"]


def block(text: str, indent: int) -> str:
    """A YAML block literal of `text` (exact: `|-` or `|+` by the trailing newlines), indented."""
    pad = " " * indent
    if "\t" in text:
        raise ValueError("tab in text")
    chomp = "-" if not text.endswith("\n") else ("" if not text.endswith("\n\n") else "+")
    body = text[:-1] if text.endswith("\n") else text
    indicator = "2" if body.startswith(" ") else ""
    lines = [(pad + line) if line else "" for line in body.split("\n")]
    return f"|{indicator}{chomp}\n" + "\n".join(lines) + ("\n" if chomp == "-" else "\n")


def dump_json_value(value, indent: int) -> str:
    text = yaml.safe_dump(value, default_flow_style=False, sort_keys=False, allow_unicode=True, width=100000)
    pad = " " * indent
    return "\n".join(pad + line if line else line for line in text.rstrip("\n").split("\n"))


out: list[str] = [HEAD.rstrip("\n"), "spec: harness/0.7.7", "name: opencode-2.2.7",
                  "host_values: [MODEL_NAME, DATE_STRING, ROOT, GIT]", "",
                  "# A call of `bash` runs as `shell` (its alias, below) and later requests show the model's name, `bash`",
                  "# (core/src/plugin/tool-input-repair.ts; Fausth 0.7.3 §8.3). OpenCode appends a note to that result, which",
                  "# the tool's binding writes (NOTES.md gap 3).",
                  "name_shown: model", ""]
out.append("""# OpenCode's tool failures are JSON envelopes, {"error":{"type":…,"message":…},"content":[]}, sent as the tool
# message's text (ai/src/protocols/shared.ts toolResultText). The host words every failure as that text: the tools'
# own errors ({error}), schema failures (the host's {reasons}, OpenCode's tool/runtime.ts wording) and unparseable
# arguments (the host's {parse_error}, publish-llm-event.ts inputFailure with its excerpt). An unknown tool's text
# is fixed (core/src/tool.ts:322) and the engine writes it, the name escaped as inside a JSON string ({tool:json},
# Fausth 0.7.3 §8.2; SPEC-DIFF O3).
texts:
  unknown_tool: '{"error":{"type":"tool.execution","message":"No tool named \\"{tool:json}\\" is currently available. Please use a tool from the available tool list."},"content":[]}'
  invalid_arguments: "{reasons}"
  malformed_arguments: "{parse_error}"
  tool_error: "{error}"

# OpenCode has no step or tool-call limit for the build agent (agent.steps unset).
limits: { max_steps: 1000000, max_tool_calls: 1000000 }

handlers:
  make_title:
    description: Launches the title agent it is handed (title.yaml) on the first user message, in the background (§13.1).
  opencode_compact:
    description: OpenCode's automatic compaction before a request, when the hook's `when` holds (host binding, compaction.ts).
  opencode_repair:
    description: OpenCode's repair of a call's arguments before they are checked (host binding, repair.ts).

hooks:
  # OpenCode names an untitled session when the first user message is admitted, concurrently with the first model
  # request (core/src/session/runner/llm.ts:201, FiberMap), not after the turn. The binding fills {message} into
  # `task` (title.ts messagePrompt), launches the title run, and answers allow without waiting.
  - id: title
    on: user_prompt
    run: make_title
    on_failure: skip
    with:
      harness: {$include: title.yaml}
      task: """ + json.dumps(title_user.replace("Count the lines in notes.txt — then write the count to count.txt.\nUse “quotes” if needed.", "{message}"), ensure_ascii=False) + """

  # OpenCode's automatic compaction (core/src/session/compaction.ts), checked before every request: when the host's
  # count (compaction.ts: the newest answer's measured size plus chars/4 of what came after it; 0 without one and
  # right after a checkpoint) reaches window − max(15%, 16,000), 85 % of a window of 106,667 or more (the hook's
  # `when`, Fausth 0.7.4 §5.5), the binding sends the
  # summary request on the unchanged thread with `prompt_first` (or `prompt_update` after an earlier checkpoint)
  # appended, `nudge` once more if the reply has none of the `headings`, then replaces the conversation with the
  # checkpoint, unwrapped (§5.4). `window` is OpenCode's default for a model its catalog doesn't know (200,000 →
  # ceiling 170,000), which is Harbor's `models: {<model>: {}}`. Texts verbatim from compaction.ts buildPrompt,
  # NUDGE and to-llm-message.ts.
  - id: compaction
    on: pre_request
    run: opencode_compact
    when: {count: tokens, min: {window: 0.85}}
    with:
      window: 200000
      prompt_first: """ + json.dumps(compaction["first"], ensure_ascii=False) + """
      prompt_update: """ + json.dumps(compaction["update"], ensure_ascii=False) + """
      nudge: """ + json.dumps(compaction["nudge"], ensure_ascii=False) + """
      headings: """ + json.dumps(compaction["headings"], ensure_ascii=False) + """
      checkpoint_open: """ + json.dumps(CHECKPOINT_OPEN) + """
      checkpoint_close: "</conversation-checkpoint>"

  # OpenCode repairs every call's arguments before it validates them (core/src/plugin/tool-input-repair.ts,
  # execute.before): string numbers and booleans, stringified objects and arrays, unknown keys of closed objects and
  # optional null/{} placeholders dropped. The repaired arguments run; later requests show the model's own text
  # (`shown: model`, spec 0.7 §5.4). Code Mode's `execute` is not repaired. The `bash` → `shell` alias: `aliases`.
  - id: repair
    on: pre_check
    run: opencode_repair
""".rstrip("\n"))
out.append("")
out.append("# The system prompt as OpenCode 2.2.7 assembles it for the build agent with these 13 tools and no MCP servers,")
out.append("# AGENTS.md or user skills (core/src/session/runner/prompt/system.txt + the tool guidance of system-prompt.ts,")
out.append("# the identity plugin's model block, then the instructions: Code Mode catalog, skills, date, environment and the")
out.append("# opencode tool's note). Host values are ${NAME}, filled at load (spec 0.7 §2.1; loader.ts supplies them, NOTES.md")
out.append("# gap 6): the standard ${PROVIDER} ${MODEL} ${CWD} (and ${YEAR} in websearch's description) and OpenCode's own")
out.append("# ${MODEL_NAME} ${DATE_STRING} (JavaScript's Date.toDateString) ${ROOT} ${GIT}.")
out.append("prompt: " + block(system, 2).rstrip("\n"))
out.append("")
out.append("# The 13 tools in OpenCode's order: the registry's tools sorted by id, then Code Mode's `execute` (Fausth §9 offers")
out.append("# them in the order declared). The wire adds `strict: false` to each (openai-chat.ts lowerTool).")
out.append("#")
out.extend("# " + line if line else "#" for line in TOOLS_HEAD.strip("\n").split("\n"))
out.append("tools:")
for t in tools:
    f = t["function"]
    assert t["type"] == "function" and f.get("strict") is False and set(f) == {"name", "description", "parameters", "strict"}
    out.append(f"  {f['name']}:")
    for line in NOTES.get(f["name"], "").strip("\n").split("\n"):
        if line:
            out.append(f"    # {line}")
    out.append("    description: " + block(f["description"], 6).rstrip("\n"))
    if f["name"] == "shell":
        out.append("    aliases: [bash]")
    out.append("    input:")
    out.append(dump_json_value(f["parameters"], 6))
text = "\n".join(out) + "\n"
(ENTRY / "harness.yaml").write_text(text)

title = f"""# OpenCode 2.2.7's title agent (core/src/plugin/agent.ts, agent "title"; core/src/session/title.ts), its own file,
# included into harness.yaml's title hook. MIT, Copyright (c) 2025 opencode.
#
# Its one request: this prompt as the system message, the framed first user message (the hook's `task`), no tools,
# streamed, no output limit (model-request.ts: titles keep the provider default). The model is the catalog's small
# model of the session's provider (model.ts Model.small: family gpt-luna, gemini-flash-lite, gemini-flash or
# claude-haiku, first found) at its lowest reasoning variant (none, minimal or low); without one, the session's
# model at a lower variant; if that request fails, once more with the session's model as selected
# (title.ts generate). The host sends those request parameters (§13.1). The title is the reply's first non-empty
# line, cut to 100 characters; it never enters the conversation.
spec: harness/0.7.7
name: opencode-2.2.7-title
prompt: {block(title_system, 2).rstrip(chr(10))}
handlers:
  save_title:
    description: Reads the title from the reply (first non-empty line, trimmed, at most 100 characters) and stores it.
hooks:
  - id: save
    on: stop
    run: save_title
limits: {{ max_steps: 1, max_tool_calls: 0, max_continues: 1 }}
"""
(ENTRY / "title.yaml").write_text(title)

# Read back and compare every string with its source.
h = yaml.safe_load(text)
assert h["prompt"] == system, "prompt differs after the round trip"
assert list(h["tools"]) == [t["function"]["name"] for t in tools]
for t in tools:
    f = t["function"]
    assert h["tools"][f["name"]]["description"] == f["description"], f["name"]
    assert h["tools"][f["name"]]["input"] == f["parameters"], f["name"]
assert yaml.safe_load(title)["prompt"] == title_system
cw = [x for x in h["hooks"] if x["id"] == "compaction"][0]["with"]
assert cw["checkpoint_open"] == CHECKPOINT_OPEN and cw["checkpoint_close"] == "</conversation-checkpoint>"
assert cw["prompt_first"] == compaction["first"] and cw["prompt_update"] == compaction["update"] and cw["nudge"] == compaction["nudge"]
print(f"harness.yaml {len(text)} bytes, title.yaml {len(title)} bytes: round trip OK")
