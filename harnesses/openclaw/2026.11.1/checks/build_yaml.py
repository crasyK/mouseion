"""Writes harness.yaml from OpenClaw 2026.11.1's own first request (a recording made by checks/run_openclaw.sh: the
published package run offline as Harbor starts it). The YAML file is the file of record; checks/renders/ keeps
what it was built from.

    .venv/bin/python -I harnesses/openclaw/2026.11.1/checks/build_yaml.py <recording.jsonl>   (needs PyYAML)

The system prompt becomes the prompt template: the run's working directory -> ${CWD}, the package directory ->
${PKG}, `openai/kit.glm-5.3-flash` in the Runtime section -> ${PROVIDER}/${MODEL}, the eligible-skills entries ->
${SKILLS}, the deferred-tool catalogue -> ${DEFERRED_TOOLS} (both depend on the machine: installed binaries,
plugins); a brand-new workspace's texts -> two line blocks `${if NEW_WORKSPACE}` (Fausth 0.7.2) and ${IDENTITY_NAME}
(an existing workspace, a task directory with .git, has none of them and `- Name: main`); the Conversation Context
section -> a line block `${if PROJECT_KEY}` (only inside a git repository); the captured values are kept in
renders/ for live runs. The tools array becomes `tools`, in OpenClaw's
order. Every string is read back through PyYAML and compared with its source.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
R = HERE / "renders"

SKILLS_OPEN, SKILLS_CLOSE = "<available_skills>\n", "\n</available_skills>"
DEFERRED_OPEN, DEFERRED_CLOSE = "Available deferred-schema tools:\n", "\n\nPolicy-approved MCP"
MODEL_LINE = "Current model identity: openai/kit.glm-5.3-flash."
NOTES_START = "Reminder: commit your changes in this workspace after edits.\n"
NOTES_END = "First visible reply must follow BOOTSTRAP.md; no generic greeting.\n"
BOOT_FILE_START = "## {cwd}/BOOTSTRAP.md\n"
STABLE_END = "<!-- /openclaw:attempt:STABLE -->"
IDENTITY_FRESH = "- **Name:**"
CONTEXT_START = "## Conversation Context\n"
IDENTITY_EXISTING = "- Name: main"


def first_request(path: Path) -> dict:
    for line in path.read_text().splitlines():
        e = json.loads(line)
        if e.get("url_path") == "/v1/chat/completions" and e.get("status") == 200:
            return json.loads(e["req_text"])
    raise SystemExit("no successful /v1/chat/completions request in the recording")


def between(text: str, a: str, b: str) -> tuple[int, int]:
    i = text.index(a) + len(a)
    j = text.index(b, i)
    return i, j


def template_of(system: str) -> tuple[str, dict[str, str]]:
    cwd = system.split("Working directory: ", 1)[1].split("\n", 1)[0]
    pkg = system.split("\nDocs: ", 1)[1].split("\n", 1)[0].removesuffix("/docs")
    i, j = between(system, SKILLS_OPEN, SKILLS_CLOSE)
    skills = system[i:j]
    k, m = between(system, DEFERRED_OPEN, DEFERRED_CLOSE)
    deferred = system[k:m]
    assert j < k or m < i
    parts = sorted([(i, j, "${SKILLS}"), (k, m, "${DEFERRED_TOOLS}")])
    out, last = "", 0
    for a, b, ph in parts:
        out += system[last:a] + ph
        last = b
    out += system[last:]
    assert "${" not in system and "$${" not in system
    # A brand-new workspace (no AGENTS.md, SOUL.md, IDENTITY.md, USER.md, memory/ and no .git in the task directory)
    # gets BOOTSTRAP.md, the Bootstrap Pending notes and an unnamed IDENTITY.md; an existing one (a repository: a
    # Terminal-Bench task with .git) gets none of the three and `- Name: main`. The texts are OpenClaw's, in line
    # blocks (Fausth 0.7.2, §2.1) on the flag NEW_WORKSPACE (SPEC-DIFF C6).
    a = out.index(NOTES_START)
    b = out.index(NOTES_END) + len(NOTES_END)
    notes = out[a:b]
    out = out[:a] + "${if NEW_WORKSPACE}\n" + notes + "${end}\n" + out[b:]
    a = out.index(BOOT_FILE_START.replace("{cwd}", cwd))
    b = out.index(STABLE_END)
    boot = out[a:b]
    out = out[:a] + "${if NEW_WORKSPACE}\n" + boot + "${end}\n" + out[b:]
    # A task directory inside a git repository (one `openclaw setup` made with `git init`, or a Terminal-Bench task's
    # own) gets the Conversation Context section with the repository's project key (`path:<repo root>`, or
    # `<host>/<path>` of its origin remote); without a repository (no git in the container: setup's `git init` fails)
    # there is none. A line block on the host value PROJECT_KEY ("" without a repository).
    a = out.index(CONTEXT_START)
    b = out.index("\n", a + len(CONTEXT_START)) + 1
    ctx = out[a:b]
    key = ctx.split("<!-- project: ", 1)[1].split(" -->", 1)[0]
    ctx = ctx.replace(f"<!-- project: {key} -->", "<!-- project: ${PROJECT_KEY} -->")
    out = out[:a] + "${if PROJECT_KEY}\n" + ctx + "${end}\n" + out[b:]
    assert out.count(IDENTITY_FRESH) == 1
    out = out.replace(IDENTITY_FRESH, "${IDENTITY_NAME}")
    out = out.replace(cwd, "${CWD}").replace(pkg, "${PKG}")
    assert out.count(MODEL_LINE) == 1
    out = out.replace(MODEL_LINE, "Current model identity: ${PROVIDER}/${MODEL}.")
    values = {"CWD": cwd, "PKG": pkg, "SKILLS": skills.replace(pkg, "${PKG}"), "DEFERRED_TOOLS": deferred,
              "NEW_WORKSPACE": "1", "IDENTITY_NAME": IDENTITY_FRESH, "PROJECT_KEY": key,
              "_notes": notes, "_boot": boot.replace(cwd, "${CWD}")}
    return out, values


def q(s: str) -> str:
    """A YAML double-quoted scalar (JSON's string syntax is valid YAML)."""
    return json.dumps(s, ensure_ascii=False)


def block(text: str, indent: int) -> str:
    """A YAML block literal of `text`: `|-`, or `|+` when it ends with line breaks (all kept)."""
    pad = " " * indent
    assert "\t" not in text and not text.startswith(" ") and "\r" not in text
    keep = text.endswith("\n")
    body = text[:-1] if keep else text
    return ("|+\n" if keep else "|-\n") + "\n".join((pad + line) if line else "" for line in body.split("\n")) + ("\n" if keep else "")


# How OpenClaw's own tools answer (seen in the offline driver's scenarios, research/openclaw-versions/tool-results.md);
# YAML comments, so they change neither the hash nor the tokens (design.md §3).
NOTES = {
    "exec": "Runs the command in the user's shell (a snapshot of its aliases, functions and environment is taken\n"
            "first). Output as produced; none: `(no output)`; exit n != 0: `\\n\\n(Command exited with code <n>)`\n"
            "appended; 127: `<cmd>: command not found\\n\\nCommand not found`. Still running after `yieldMs` (10,000 ms):\n"
            "`Command still running (session <name>, pid <pid>). Use process (...) for follow-up. ...` (random name).\n"
            "Long output: head and tail around `⚠️ [... middle content omitted — showing head and tail ...]`.",
    "process": "Background exec sessions: `list` (`<name> running   11s :: <command>`), `poll`, `log`, ...;\n"
               "unknown id: `No session found for <id>`.",
    "read": "Text as is (pi's caps: 2,000 lines or 50 KB). A missing file: a JSON object, pretty-printed:\n"
            "`{\\n  \"status\": \"error\",\\n  \"tool\": \"read\",\\n  \"error\": \"File not found: <abs path>.\"\\n}`.",
    "write": "`Successfully wrote <n> bytes to <path>`.",
    "dispatch_action": "Calls a deferred tool (the catalogue in the prompt) by id with `args`.",
}

HEAD = """# OpenClaw 2026.11.1 (github.com/openclaw/openclaw, tag v2026.11.1, commit 4ffdd2047d192dd65554de3c8c46c0e0197c6e2a;
# npm openclaw@2026.11.1), rebuilt as a Fausth harness.
# MIT License, Copyright (c) 2026 OpenClaw Foundation: the prompt, the workspace templates it embeds, the tool
# descriptions and schemas and the texts below are OpenClaw's (the full notice is in NOTES.md).
#
# Scope: what Harbor 0.27.0's openclaw adapter runs with Mouseion's model entry (runs/2026-11-26-openclaw-rec1):
# `openclaw setup --baseline --workspace .` in the task directory, then `openclaw agent --local --json --thinking high
# --agent main --model openai/kit.glm-5.3-flash --message <task>`, provider `openai` on a custom base URL (Chat
# Completions), the model entry `reasoning: true`, `maxTokens` 131072, `contextWindow` 524288 (KIT's), `tools.deny:
# [message]`, Linux, bash.
#
# Generated by checks/build_yaml.py from OpenClaw's own first request (checks/renders/); edit there, not here.
#
# OpenClaw writes earlier calls' arguments back as JSON.stringify of the parsed arguments
# (packages/ai/src/openai-completions-messages.ts: `arguments: JSON.stringify(toolCall.arguments)`): Fausth's default
# argument text, `model_order` (spec 0.7 §9.4), so the file names no `argument_text`.
"""


def main() -> None:
    rec = Path(sys.argv[1])
    req = first_request(rec)
    system = req["messages"][0]["content"]
    template, values = template_of(system)
    R.mkdir(exist_ok=True)
    (R / "system-prompt.txt").write_text(template)
    (R / "skills.txt").write_text(values["SKILLS"])
    (R / "deferred-tools.txt").write_text(values["DEFERRED_TOOLS"])
    (R / "bootstrap-notes.txt").write_text(values.pop("_notes"))
    (R / "bootstrap-file.txt").write_text(values.pop("_boot"))
    (R / "tools.json").write_text(json.dumps(req["tools"], ensure_ascii=False, indent=2) + "\n")
    with_texts = json.loads((HERE / "texts.json").read_text())

    out = [HEAD, "spec: harness/0.7.7\n", "name: openclaw-2026.11.1\n", "host_values: [PKG, SKILLS, DEFERRED_TOOLS, NEW_WORKSPACE, IDENTITY_NAME, PROJECT_KEY]\n\n"]
    out.append("""# Tool results reach the model as the tools wrote them (a failed one too). An unknown tool's text is pi's
# (`Tool <name> not found`); a schema failure is OpenClaw's validator text (packages/llm-core/src/validation.ts),
# its reasons from the host (`  - <path>: <message>` lines); OpenClaw coerces types before it checks (the
# openclaw-coerce hook). A call whose arguments aren't JSON fails the whole reply before any call runs ("Provider
# returned an incomplete or malformed tool call"): the openclaw-reply hook ends or retries, so malformed_arguments
# is never shown.
texts:
  unknown_tool: "Tool {tool} not found"
  invalid_arguments: "Validation failed for tool \\"{tool}\\":\\n{reasons}\\n\\nReceived arguments:\\n{args_indented}"
  malformed_arguments: "{text}"
  tool_error: "{error}"

# OpenClaw sets no step limit for a one-shot run.
limits: { max_steps: 1000000, max_tool_calls: 1000000 }

handlers:
  openclaw_task:
    description: The task as OpenClaw admits it, a timestamp before and the relocated Runtime line after (host binding, run.ts).
  openclaw_runtime_context:
    description: OpenClaw's runtime-context message at the start of every attempt (host binding, run.ts).
  openclaw_names:
    description: OpenClaw's tool-name resolution for a reply's calls (host binding, names.ts).
  openclaw_reply:
    description: OpenClaw's per-reply recovery (incomplete turns, failed requests, malformed calls; host binding, run.ts).
  openclaw_coerce:
    description: OpenClaw's schema-gated type coercion before the schema check (host binding, coerce.ts).
  openclaw_memory:
    description: The memory index's start-up sync, which embeds the workspace's memory files (host binding, memory.ts).

hooks:
""")
    W = with_texts
    out.append(f"""  # The task message (embedded-agent-runner, attempt-prompt-build): `[<Www YYYY-MM-DD HH:MM TZ>] ` + the task, then
  # the system prompt's relocatable Runtime region, which packages/ai's convertMessages moves to the end of the first
  # user message (`\\n\\n` + the line). The binding fills the {{placeholders}} (spec §2.1 doesn't fill `with`).
  - id: openclaw-task
    on: user_prompt
    run: openclaw_task
    with:
      stamp: {q(W["stamp"])}
      runtime: {q(W["runtime"])}
  # Memory: at session start the index syncs the workspace's memory files (MEMORY.md, USER.md, memory/**/*.md;
  # `openclaw setup` wrote USER.md) and embeds their chunks at the model provider (`POST /embeddings`,
  # text-embedding-3-small). KIT answers 500, so it tries three times and degrades to keyword search; no later
  # sync embeds again. Side requests only: the model sees nothing. OpenClaw opens the index only for the project memory
  # bootstrap, which needs a project key (prepareProjectMemoryBootstrap): outside a git repository (project_key "")
  # there is no sync and no embeddings request.
  - id: openclaw-memory
    on: session_start
    run: openclaw_memory
    with: {{model: text-embedding-3-small, attempts: 3, project_key: "${{PROJECT_KEY}}"}}
  # The runtime-context message (role user; `developer` with compat.supportsDeveloperRole): after the task at the
  # first request, and again at the start of every later attempt (a retry). The binding answers add_context with
  # `wrap: false`: a user message of its own, unwrapped, never merged (Fausth 0.7.2, §5.4; NOTES.md gap 3).
  - id: openclaw-runtime-context
    on: pre_request
    run: openclaw_runtime_context
    with:
      header: {q(W["context_header"])}
      blocks: {json.dumps(W["context_blocks"], ensure_ascii=False)}
      footer: {q(W["context_footer"])}
  # Before any call runs, OpenClaw resolves each call's name against the offered tools (attempt-tool-call-name-
  # resolution.ts): trimmed, its policy alias (`bash` -> `exec`, `apply-patch` -> `apply_patch`), case-insensitive,
  # structured (`functions.exec`). The call runs under the resolved name, and later requests show it.
  - id: openclaw-names
    on: post_response
    run: openclaw_names
  # A reply OpenClaw doesn't answer with its calls: a failed request (HTTP error, broken stream), a reply without
  # visible text (reasoning only, empty), a call whose arguments aren't JSON, a cut-off reply. OpenClaw then ends the
  # run or starts another attempt that appends `[<stamp>] <instruction>` and a fresh runtime-context message (or,
  # after settled tools, a text-only finalization request without the system prompt and tools). The instructions
  # (run/incomplete-turn-recovery.ts, run/session-prompt-state.ts):
  - id: openclaw-reply
    on: post_response
    run: openclaw_reply
    with:
      instructions: {json.dumps(W["instructions"], ensure_ascii=False)}
  # OpenClaw's validator coerces values to the schema's types before it checks (packages/llm-core/src/validation.ts:
  # "10" -> 10, "true" -> true, a JSON string -> its array or object, null -> "" / 0 / false); the call then runs
  # with the coerced values, and later requests show the model's own text (`shown: model`).
  - id: openclaw-coerce
    on: pre_check
    run: openclaw_coerce

""")
    out.append("# The prompt as OpenClaw sends it (52 KB with its values). The two line blocks `${if NEW_WORKSPACE}` (Fausth 0.7.2,\n"
               "# §2.1) hold OpenClaw's texts for a brand-new workspace (checks/renders/bootstrap-notes.txt, bootstrap-file.txt; the\n"
               "# task directory had no .git, AGENTS.md, SOUL.md, IDENTITY.md, USER.md or memory/): NEW_WORKSPACE is \"1\" there and\n"
               "# \"\" for an existing one, which gets neither and no blank line in their place; ${IDENTITY_NAME} is `- **Name:**` or\n"
               "# `- Name: main` (NOTES.md gap 4, SPEC-DIFF C6). The line block `${if PROJECT_KEY}` holds the Conversation Context\n"
               "# section, which OpenClaw writes only inside a git repository: PROJECT_KEY is its project key there (`path:<repo\n"
               "# root>` without an origin remote) and \"\" outside one (a container without git, where setup's `git init` fails).\n")
    out.append("prompt: " + block(template, 2) + ("" if template.endswith("\n") else "\n") + "\n")
    out.append("tools:\n")
    for t in req["tools"]:
        f = t["function"]
        assert list(t) == ["type", "function"] and list(f) == ["name", "description", "parameters"], t.keys()
        if f["name"] in NOTES:
            out.append("".join(f"  # {line}\n" for line in NOTES[f["name"]].split("\n")))
        out.append(f"  {f['name']}:\n    description: {q(f['description'])}\n    input: {json.dumps(f['parameters'], ensure_ascii=False)}\n")
    text = "".join(out)
    (ENTRY / "harness.yaml").write_text(text)
    # read back
    h = yaml.safe_load(text)
    assert h["prompt"] == template, "prompt differs after the YAML round trip"
    assert list(h["tools"]) == [t["function"]["name"] for t in req["tools"]]
    for t in req["tools"]:
        f = t["function"]
        assert h["tools"][f["name"]] == {"description": f["description"], "input": f["parameters"]}
    hooks = {k["id"]: k for k in h["hooks"]}
    assert hooks["openclaw-reply"]["with"]["instructions"] == W["instructions"]
    assert hooks["openclaw-runtime-context"]["with"]["blocks"] == W["context_blocks"]
    print(f"harness.yaml: prompt {len(template)} chars, {len(req['tools'])} tools; values {sorted(values)}")


if __name__ == "__main__":
    main()
