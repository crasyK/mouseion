"""Writes harness.yaml, title.yaml and writer.yaml from MiMo Code 0.1.17's own renders (the YAML files are of record).

    .venv/bin/python harnesses/mimo-code/0.1.17/checks/build_yaml.py

Inputs: research/mimo-code-versions/ (made by its driver from MiMo's own `mimo run`, from source; checks/static_check.sh
compares every request of the shipped binary with the rebuild's): system-prompt-0.1.17.txt (`${XDG_DATA_HOME}` as the
only host value), tools-0.1.17.json (as sent, MiMo's registry order), example-request-0.1.17.json (the title request);
and checks/data/ (taken from the shipped binary's own checkpoint-writer request, scenario s5-checkpoint):
writer-prompt-0.1.17.txt (the writer's task, paths as ${XDG_DATA_HOME}, ${SESSION_ID}, ${PROJECT_ID}) and
writer-tools-0.1.17.json (the writer's tool order and its two extra tools). Every text is read back through PyYAML and
compared with its source.

MIT License. Copyright (c) 2026 MiMo Code, Xiaomi Corporation. Copyright (c) 2025 opencode. The texts copied into the
YAML files are MiMo's; NOTES.md has the full notice and what MiMo's USE_RESTRICTIONS.md says.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
RESEARCH = ENTRY.parents[2] / "research" / "mimo-code-versions"
NOTICE = """# MIT License. Copyright (c) 2026 MiMo Code, Xiaomi Corporation. Copyright (c) 2025 opencode. The prompt, tool texts
# and other wording below are MiMo Code's, copied under that licence; the full notice and what MiMo's
# USE_RESTRICTIONS.md asks are in NOTES.md. Local only until the user decides (NOTES.md, "For the user")."""

template = (RESEARCH / "system-prompt-0.1.17.txt").read_text()
tools = json.loads((RESEARCH / "tools-0.1.17.json").read_text())
example = json.loads((RESEARCH / "example-request-0.1.17.json").read_text())
writer_task = (HERE / "data" / "writer-prompt-0.1.17.txt").read_text()
writer_tools = json.loads((HERE / "data" / "writer-tools-0.1.17.json").read_text())
for t in [template, writer_task, *(x["function"]["description"] for x in tools)]:
    assert "$${" not in t and "\t" not in t
assert template.count("${") == template.count("${XDG_DATA_HOME}") == 26
names = [t["function"]["name"] for t in tools]
assert len(names) == 17
UNAVAILABLE = "Model tried to call unavailable tool '{tool}'. Available tools: " + ", ".join(names) + "."

title_req = example["title_request"]
TITLE_SYSTEM_1 = title_req["messages"][0]["content"]
TITLE_SYSTEM_2 = title_req["messages"][1]["content"]
title_user = title_req["messages"][2]["content"]
TITLE_HEAD = title_user[:title_user.index("<conversation>\n") + len("<conversation>\n")]
assert title_user.endswith("\n</conversation>")
TITLE_TOOL = title_req["tools"][0]["function"]

SESSION_ENV = ("<system-reminder>\nSession environment:\n- Session directory: ${CWD}\n${if GIT_ROOT}\n"
               "- Git repository root: ${GIT_ROOT}\n${end}\n${if NO_GIT}\n- Not inside a git repository\n${end}\n"
               "- Platform: ${PLATFORM}\nRelative paths in tool calls resolve against the session directory.\n</system-reminder>")
MEMORY_PATHS = ("<system-reminder>\nMemory paths for this conversation — the real values of `<project_id>` and "
                "`<session_id>` in the Memory system instructions:\n"
                "- Project memory: ${XDG_DATA_HOME}/mimocode/memory/projects/${PROJECT_ID}/MEMORY.md\n"
                "- Current session memory directory: ${XDG_DATA_HOME}/mimocode/memory/sessions/${SESSION_ID}/\n"
                "</system-reminder>")
LOOP_STREAK = ("<system-reminder>\nYour last 3 steps have been identical — you appear to be\nrepeating the same action "
               "without making progress. Stop and reconsider:\nthe current approach is not working. Try a different "
               "strategy, use a\ndifferent tool, or if you are blocked, explain the blocker to the user\ninstead of "
               "repeating the same step again.\n</system-reminder>")
NUDGE = ("<system-reminder>\nThe previous attempt at this checkpoint had validation errors. Read your output at the "
         "absolute paths below, fix ONLY the issues listed, and write again. Other content may stay the same.\n\n"
         "${CHECKPOINT_ISSUES}\n\n"
         "CHECKPOINT_PATH = ${XDG_DATA_HOME}/mimocode/memory/sessions/${SESSION_ID}/checkpoint.md\n"
         "MEMORY_PATH     = ${XDG_DATA_HOME}/mimocode/memory/projects/${PROJECT_ID}/MEMORY.md\n</system-reminder>")
NOT_PERMITTED = "The \"{tool}\" tool is not in this actor's whitelist. Allowed tools: read, write, edit, apply_patch, glob, grep, task."

INVALID_TOOL = {"description": "Do not use", "input": {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
    "properties": {"tool": {"type": "string"}, "error": {"type": "string"}},
    "required": ["tool", "error"], "additionalProperties": False}}


def block(text: str, indent: int) -> str:
    """A YAML block literal of `text` (exact: `|-`, `|` or `|+` by the trailing newlines), indented."""
    pad = " " * indent
    chomp = "-" if not text.endswith("\n") else ("" if not text.endswith("\n\n") else "+")
    body = text[:-1] if text.endswith("\n") else text
    indicator = "2" if body.startswith(" ") else ""
    lines = [(pad + line) if line else "" for line in body.split("\n")]
    return f"|{indicator}{chomp}\n" + "\n".join(lines) + "\n"


def value(v, indent: int) -> str:
    text = yaml.safe_dump(v, default_flow_style=False, sort_keys=False, allow_unicode=True, width=100000)
    pad = " " * indent
    return "\n".join(pad + line if line else line for line in text.rstrip("\n").split("\n"))


def tool_entries(entries: list[tuple[str, str, dict]], hidden: tuple[str, ...] = ()) -> list[str]:
    out = ["tools:"]
    for name, desc, schema in entries:
        out.append(f"  {name}:")
        out.append("    description: " + block(desc, 6).rstrip("\n"))
        if name in hidden:
            out.append("    offered: false")
        out.append("    input:")
        out.append(value(schema, 6))
    return out


def common(handlers_extra: str) -> list[str]:
    return [
        "# MiMo's failures are plain text in the tool message. Schema failures are MiMo's own (zod's prettifyError behind",
        "# `Invalid arguments for the <tool> tool:\\n`), given by the host as {reasons} (NOTES.md gap 6). Unknown tools and",
        "# argument texts that aren't JSON never reach the engine's texts: the `invalid-calls` hook renames them to the",
        "# hidden `invalid` tool first, as MiMo's experimental_repairToolCall does.",
        "texts:",
        f"  unknown_tool: {json.dumps(UNAVAILABLE)}",
        "  invalid_arguments: \"{reasons}\"",
        "  malformed_arguments: \"{parse_error}\"",
        "  tool_error: \"{error}\"",
        "",
        "# MiMo sends every call's argument text back as JSON.stringify of the AI SDK's parsed input: the default form.",
        "argument_text: model_order",
        "",
        "handlers:",
        "  mimo_calls:",
        "    description: \"experimental_repairToolCall (session/llm.ts, util/tool-compat.ts): an unknown tool or an argument text that",
        "      doesn't parse (after the \\\\u-escape repair) becomes a call of the hidden `invalid` tool; JSON that isn't an",
        "      object ends the session (host binding).\"",
        "  mimo_invalid_args:",
        "    description: The `invalid` call's arguments, {tool, error}, sent back as MiMo stores them (host binding).",
        "  mimo_zod:",
        "    description: \"zod's view of the arguments: unknown members stripped, read's offset/limit coerced to numbers; the",
        "      model's text stays (host binding).\"",
        handlers_extra,
    ]


INVALID_HOOKS = """  # experimental_repairToolCall (session/llm.ts:713): a call of a tool MiMo doesn't offer, or whose argument text
  # isn't JSON even after util/tool-compat.ts's \\u-escape repair, is renamed to the hidden `invalid` tool with the
  # arguments {"tool": <the model's name>, "error": <the AI SDK's message>}; a repaired text runs and goes back as
  # repaired. JSON that isn't an object (`[1, 2]`) fails MiMo's part schema and ends the session (`end`).
  - id: invalid-calls
    on: post_response
    run: mimo_calls
  - id: invalid-input
    on: pre_check
    match: invalid
    run: mimo_invalid_args
  # zod (tool/tool.ts parameters.parse): an object schema strips members it doesn't declare, and read's offset and
  # limit are z.coerce.number(); the tool runs with the model's arguments and the history shows the model's text.
  - id: zod
    on: pre_check
    match: [read]
    run: mimo_zod
  - id: zod-strip
    on: pre_check
    match: [%s]
    run: mimo_zod"""


def check(path: Path, expect: dict) -> None:
    doc = yaml.safe_load(path.read_text())
    for k, v in expect.items():
        got = doc
        for part in k.split("/"):
            got = got[int(part)] if isinstance(got, list) else got[part]
        assert got == v, (path.name, k)


def main() -> None:
    main_tools = [(t["function"]["name"], t["function"]["description"], t["function"]["parameters"]) for t in tools]
    strip_ids = ", ".join(n for n in names if n != "read")
    prompt = template + "\n\n${INSTRUCTIONS}"
    out = [
        "# MiMo Code 0.1.17 (XiaomiMiMo/MiMo-Code v0.1.17, 3704f8d; release asset mimocode-linux-x64.tar.gz, sha256",
        "# 0e08c70e…52b0), rebuilt on Fausth 0.7.2. Generated by checks/build_yaml.py; NOTES.md has the gap table.",
        NOTICE,
        "#",
        "# What Harbor runs through our wrapper (runs/2026-11-27-mimo-code-rec1/): `mimo --model=kit/kit.glm-5.3-flash run",
        "# --format=json --variant high --thinking --dangerously-skip-permissions -- <task>`, provider id `kit`",
        "# (@ai-sdk/openai-compatible), the model with a `high` variant (reasoningEffort high) and no limit (MiMo assumes",
        "# 1,000,000), MIMOCODE_FAKE_VCS=git, analytics off. The `build` agent with its 17 tools, no MCP, no user skills",
        "# (MiMo's 21 built-in ones), memory and checkpoints on, Linux.",
        "spec: harness/0.7.8",
        "name: mimo-code-0.1.17",
        "host_values: [XDG_DATA_HOME, INSTRUCTIONS, GIT_ROOT, NO_GIT, PLATFORM, PROJECT_ID, SESSION_ID, USABLE_CONTEXT]",
        "",
        "# The build agent has no step limit.",
        "limits: { max_steps: 1000000, max_tool_calls: 1000000 }",
        "",
        *common("""  mimo_message:
    description: "`mimo run`'s message: the task quoted as cli/cmd/run.ts quotes an argv word with a space, then \\"\\\\n\\" and the
      empty stdin; then the hook's two reminders, each a part of the same user message (host binding)."
  mimo_loop:
    description: "The repeated-step nudge (session/prompt.ts), when its `when` holds (three finished steps with the same
      calls, and the first time): the hook's reminder becomes a part of the user message (host binding)."
  mimo_checkpoint:
    description: "session/prune.ts fireCheckpoints: launches the checkpoint writer it is handed (writer.yaml) each time the
      reported tokens cross another threshold of `usable`'s ladder (prune.ts defaultThresholdsFor; §13.1, in the
      background)."
  mimo_rebuild:
    description: "session/prompt.ts's overflow check (overflow.ts isOverflow: the last reply's reported total reaches the
      usable window, the hook's `when`): MiMo discards the context and rebuilds it from checkpoint.md. Not built
      (NOTES.md gap 19): the binding ends the run there (host binding)."
  make_title:
    description: Launches the title agent it is handed (title.yaml) on the admitted message, in the background (§13.1)."""),
        "",
        "hooks:",
        "  # cli/cmd/run.ts: each argv word holding a space is written `\"…\"` with `\"` as `\\\"`, then \"\\n\" + stdin (not a TTY:",
        "  # Harbor's </dev/null). session/prompt.ts adds the session-environment and memory-paths reminders as synthetic",
        "  # parts of the same message before the first request (once per context window); the wire sends the three as",
        "  # the parts of one user message, split at the reminders' first lines (NOTES.md gap 2).",
        "  - id: message",
        "    on: user_prompt",
        "    run: mimo_message",
        "    with:",
        f"      session_env: {json.dumps(SESSION_ENV, ensure_ascii=False)}",
        f"      memory_paths: {json.dumps(MEMORY_PATHS, ensure_ascii=False)}",
        "",
        "  # The title (session/prompt.ts genTitleAttempt), forked at the first prompt: a request of its own, concurrent with",
        "  # the first main request. The binding builds the title agent's user text: `head`, the admitted message's own",
        "  # text (trimmed), \"\\n</conversation>\".",
        "  - id: title",
        "    on: user_prompt",
        "    run: make_title",
        "    on_failure: skip",
        "    with:",
        "      harness: {$include: title.yaml}",
        f"      head: {json.dumps(TITLE_HEAD, ensure_ascii=False)}",
        "",
        "  # The repeated-step nudge: before a request, when the last three finished steps made the same calls (tool name",
        "  # and arguments with sorted keys: a streak, Fausth 0.7.4 §5.5), the reminder is appended to the user message as",
        "  # a fourth part, once (`fired`: `mimo run` has one user message, which then carries it): `replace_context` with",
        "  # `messages` writes that message again and keeps the rest (spec 0.7.2 §5.4). Before the checkpoint hook, as in MiMo:",
        "  # the chain goes on after a replace_context (Fausth 0.7.5 §5.2), so a writer forked in the same step sees it.",
        "  - id: loop-streak",
        "    on: pre_request",
        "    run: mimo_loop",
        "    when: [{streak: steps, same: call, min: 3}, {count: fired, max: 0}]",
        "    with:",
        f"      reminder: {json.dumps(LOOP_STREAK, ensure_ascii=False)}",
        "",
        "  # The checkpoint writer (session/checkpoint.ts tryStartCheckpointWriter): at the start of each step, every",
        "  # threshold the last reply's reported total crossed launches the writer unless one is running. The ladder is",
        "  # prune.ts's over the usable window, the host value USABLE_CONTEXT (⌊0.9 × the window⌋: 900,000 for the assumed",
        "  # 1,000,000, 5 % steps; 63,000 under MIMOCODE_COMPACTION_MAX_CONTEXT=70000, 20 % steps clamped to 50,000).",
        "  # The writer forks the main request's system",
        "  # prompt and messages up to MiMo's boundary (NOTES.md gaps 9, 10); its task is `task` filled when the hook fires.",
        "  - id: checkpoint",
        "    on: pre_request",
        "    run: mimo_checkpoint",
        "    with:",
        "      harness: {$include: writer.yaml}",
        "      usable: \"${USABLE_CONTEXT}\"",
        "      task: " + block(writer_task, 8).rstrip("\n"),
        "",
        "  # The rebuild (session/prompt.ts, after fireCheckpoints): when the last reply's reported total (provider usage:",
        "  # total_tokens) reaches the usable window, MiMo rebuilds the context from checkpoint.md. The binding ends the",
        "  # run there (NOTES.md gap 19: the rebuilt message isn't built). `min` is the usable window: 900,000 here; a",
        "  # runner sets it at load for MIMOCODE_COMPACTION_MAX_CONTEXT (`--max-context`).",
        "  - id: rebuild",
        "    on: pre_request",
        "    run: mimo_rebuild",
        "    when: {count: tokens, min: 900000}",
        "",
        INVALID_HOOKS % strip_ids,
        "",
        "# The system prompt as MiMo 0.1.17 assembles it for the build agent (session/llm.ts LLM.system, parts joined with",
        "# \"\\n\\n\"): session/prompt/default.txt, the `# Memory system` section, the 21 built-in skills, then instruction",
        "# files (`Instructions from: <path>\\n<content>`, a slot: §2.1 step 3). It is frozen per session",
        "# (SessionPrefixSnapshot); its host values are the data directory and the instruction files.",
        "prompt: " + block(prompt, 2).rstrip("\n"),
        "",
        "# MiMo's 17 tools in its registry order, and the hidden `invalid` (tool/invalid.ts), which MiMo registers but never",
        "# offers (activeTools leaves it out): `offered: false` (Fausth 0.7.3 §9; NOTES.md gap 3).",
        *tool_entries(main_tools + [("invalid", INVALID_TOOL["description"], INVALID_TOOL["input"])], ("invalid",)),
    ]
    (ENTRY / "harness.yaml").write_text("\n".join(out) + "\n")

    title = [
        "# MiMo Code 0.1.17's title agent (session/prompt.ts genTitleAttempt), its own file, included into harness.yaml's",
        "# title hook.",
        NOTICE,
        "#",
        "# One request: STRUCTURED_OUTPUT_SYSTEM_PROMPT as the system prompt, the title instruction as a second system",
        "# message, the user text the hook's binding builds, the one tool StructuredOutput (tool_choice auto). The model is",
        "# the session's (no `lite` group, no small_model), without the session's variant: no reasoning_effort;",
        "# max_tokens 128,000. The title is the first StructuredOutput call's `title`; it never enters the conversation.",
        "spec: harness/0.7.8",
        "name: mimo-code-0.1.17-title",
        "prompt: " + block(TITLE_SYSTEM_1, 2).rstrip("\n"),
        "hooks:",
        "  # the second system message: a context message (spec 0.7.2 §5.4)",
        "  - id: instruction",
        "    on: session_start",
        "    run: core_context",
        "    with:",
        "      text: " + json.dumps(TITLE_SYSTEM_2, ensure_ascii=False),
        "      message: { role: system }",
        "limits: { max_steps: 1, max_tool_calls: 1, max_continues: 0 }",
        *tool_entries([("StructuredOutput", TITLE_TOOL["description"], TITLE_TOOL["parameters"])]),
    ]
    (ENTRY / "title.yaml").write_text("\n".join(title) + "\n")

    by_name = {t["function"]["name"]: t["function"] for t in tools}
    for t in writer_tools["extra"]:
        by_name[t["function"]["name"]] = t["function"]
    wt = [(n, by_name[n]["description"], by_name[n]["parameters"]) for n in writer_tools["order"]]
    writer = [
        "# MiMo Code 0.1.17's checkpoint writer (session/checkpoint.ts, agent `checkpoint-writer`), its own file, included",
        "# into harness.yaml's checkpoint hook.",
        NOTICE,
        "#",
        "# A sub-agent in a child session with the parent's prefix (`checkpoint.fork` true, the default): the main request's",
        "# system prompt (${PARENT_SYSTEM}, given by the launching host), the main conversation up to the boundary (put",
        "# in front by the wire: NOTES.md gap 9), then its task as a user message. The parent's tool list as the writer's",
        "# permission sees it (question and plan_exit, which the headless main run denies, are back: 19), but only read,",
        "# write, edit, apply_patch, glob, grep and task run (the host refuses the others with MiMo's whitelist text, a tool",
        "# result). No variant (no reasoning_effort), max_tokens 128,000.",
        "# After it stops, checkpoint.md is validated; on errors it is nudged again, at most three times (MAX_PRE_REACT).",
        "spec: harness/0.7.8",
        "name: mimo-code-0.1.17-checkpoint-writer",
        "host_values: [PARENT_SYSTEM, XDG_DATA_HOME, PROJECT_ID, SESSION_ID, CHECKPOINT_ISSUES]",
        "prompt: \"${PARENT_SYSTEM}\"",
        "limits: { max_steps: 1000000, max_tool_calls: 1000000, max_continues: 3 }",
        *common("""  mimo_validate:
    description: "checkpoint-validator.ts and the splitover plugin's preStop: checks checkpoint.md after the writer stops and
      nudges it with the errors (CHECKPOINT_ISSUES, filled when the hook fires) (host binding).\""""),
        "",
        "hooks:",
        INVALID_HOOKS % ", ".join(n for n in writer_tools["order"] if n != "read"),
        "  # the validation nudge: a user message of its own (spec 0.7.2 `wrap: false`).",
        "  - id: validate",
        "    on: stop",
        "    run: mimo_validate",
        "    with:",
        f"      text: {json.dumps(NUDGE, ensure_ascii=False)}",
        *tool_entries(wt + [("invalid", INVALID_TOOL["description"], INVALID_TOOL["input"])], ("invalid",)),
    ]
    (ENTRY / "writer.yaml").write_text("\n".join(writer) + "\n")

    check(ENTRY / "harness.yaml", {"prompt": prompt, "hooks/0/with/session_env": SESSION_ENV,
                                   "hooks/2/with/task": writer_task, "tools/bash/description": by_name["bash"]["description"]})
    h = yaml.safe_load((ENTRY / "harness.yaml").read_text())
    assert list(h["tools"]) == names + ["invalid"]
    for t in tools:
        assert h["tools"][t["function"]["name"]]["input"] == t["function"]["parameters"]
        assert h["tools"][t["function"]["name"]]["description"] == t["function"]["description"]
    w = yaml.safe_load((ENTRY / "writer.yaml").read_text())
    assert list(w["tools"]) == writer_tools["order"] + ["invalid"]
    for n in writer_tools["order"]:
        assert w["tools"][n]["description"] == by_name[n]["description"] and w["tools"][n]["input"] == by_name[n]["parameters"]
    check(ENTRY / "title.yaml", {"prompt": TITLE_SYSTEM_1, "hooks/0/with/text": TITLE_SYSTEM_2})
    print("harness.yaml, title.yaml, writer.yaml written and read back")


if __name__ == "__main__":
    main()
