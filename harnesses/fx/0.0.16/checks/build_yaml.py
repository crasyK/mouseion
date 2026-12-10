"""Writes harness.yaml and subagent-run.yaml from fx 0.0.16's own texts: research/fx-versions/system-prompt-0.0.16.txt,
first-messages-0.0.16.txt and tools-0.0.16.json (dumped from the released binary's own requests, offline). The two
files are the files of record; checks/static_check.sh then compares the rebuild's requests with fresh captures of the
binary, byte for byte.

    .venv/bin/python -I harnesses/fx/0.0.16/checks/build_yaml.py [--check]     (needs PyYAML, as Fausth does)

With --check nothing is written: the files must equal what this script generates.

Every string is read back through PyYAML and compared with its source.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
R = HERE.parents[3] / "research" / "fx-versions"
base = (R / "system-prompt-0.0.16.txt").read_text()
tools = json.loads((R / "tools-0.0.16.json").read_text())


def first_messages() -> list[str]:
    """Messages 2-8 of first-messages-0.0.16.txt (each followed by one line break before the next header)."""
    text = (R / "first-messages-0.0.16.txt").read_text()
    parts = re.split(r"^===== message \d of 8: [^\n]*=====\n", text, flags=re.M)[1:]
    return [p[:-1] for p in parts]


msgs = first_messages()
web, project, mcp, turn, perms, language, task = msgs
assert task == "${TASK}"
# The turn context's values (prompt-assembly.md §2): written by fx's context.zig buildTurnContextFragment.
turn_t = (turn.replace("workspace_root: ${CWD}", "workspace_root: ${WORKSPACE_ROOT}")
          .replace("operating_system: Linux ${KERNEL_RELEASE}", "operating_system: ${OS} ${KERNEL_RELEASE}")
          .replace("shell_path: /bin/bash", "shell_path: ${SHELL_PATH}")
          .replace("git_worktree: unknown", "${if GIT_BRANCH}\ngit_branch: ${GIT_BRANCH}\n${end}\n${GIT_STATE}"))
assert turn_t.count("${") == 11, turn_t


def q(s: str) -> str:
    """A YAML double-quoted scalar (JSON's string syntax is valid YAML)."""
    return json.dumps(s, ensure_ascii=False)


def block(text: str, indent: int) -> str:
    """A YAML block literal of `text`: `|-`, or `|+` when it ends with line breaks (all kept)."""
    pad = " " * indent
    assert "\t" not in text and not text.startswith(" ")
    keep = text.endswith("\n")
    body = text[:-1] if keep else text
    return ("|+\n" if keep else "|-\n") + "\n".join((pad + line) if line else "" for line in body.split("\n")) + "\n"


# How fx's own tools answer (src/tools/*, src/core/tooling/*; seen in checks/scenarios). YAML comments: they change
# neither the hash nor the tokens (design.md §3).
NOTES = {
    "read_file": ["`<path>…</path>\\n<content>\\n` + numbered lines (`<n>\\t<line>`) + `</content>`, windows of up to",
                  "400 lines with a trailer; a missing file: `Path not found: <path>`."],
    "glob_files": ["Matching paths (or a count with mode count)."],
    "grep_files": ["Matching lines with paths and line numbers."],
    "edit_file": ["`edited <name> (<n> bytes)`; failures such as `edit_file failed: old_string not found in file. Re-read",
                  "the file to see its current contents; if the change is already applied, do not retry this edit.`"],
    "write_file": ["`wrote <name> (<n> bytes)`."],
    "shell": ["A JSON envelope, keys in this order: session_id, state, backend, persistence, output_truncated,",
              "output_incomplete, output_terminal_safe, full_output_handle, exit_code, signal, termination_indeterminate,",
              "duration_ms (measured), accepted_bytes, error, retry_guidance, output_delta (the output, cut at 16,384",
              "characters). A nonzero exit, a signal, a lost or stopped process is a failed result (fx's retry rules).",
              "Arguments are decoded by the tool itself (an action-field correction JSON when they don't fit); a missing",
              "`action` that the fields name, or an exact {\"request\": {…}} wrapper, is repaired first (hook fx-args)."],
    "subagent": ["`run`: a child run of subagent-run.yaml (13 tools, no subagent) on `task`; answers",
                 "`{\"ok\":true,\"result\":<the child's last text>,\"error_code\":null}`. `message` (persistent, queued",
                 "children whose results arrive later) is not rebuilt (NOTES.md gap 11)."],
    "capability_search": ["MCP capability search (no MCP servers under Harbor)."],
    "skill": ["Reads an advertised skill (none under Harbor)."],
    "install_skill": ["Installs a skill from a source."],
    "mcp_select_tool": ["Makes a discovered MCP tool callable (none under Harbor)."],
    "ask_user_question": ["Unavailable in a noninteractive run (fx ask)."],
    "web_fetch": ["Fetches a public URL itself (not through the model endpoint)."],
    "read_tool_result": ["Slices of a stored result by handle (byte ranges, line query)."],
}


def tools_yaml(skip: tuple[str, ...] = ()) -> str:
    out = ["tools:"]
    for t in tools:
        f = t["function"]
        assert t["type"] == "function" and list(t) == ["type", "function"] and list(f) == ["name", "description", "parameters"]
        if f["name"] in skip:
            continue
        out.append(f"  {f['name']}:")
        for line in NOTES[f["name"]]:
            out.append(f"    # {line}")
        out.append(f"    description: {q(f['description'])}")
        out.append(f"    input: {json.dumps(f['parameters'], ensure_ascii=False)}")
    return "\n".join(out) + "\n"


LICENCE = """\
# Apache-2.0. The prompt, the context texts and the tool texts and schemas are Vercel's:
#   Copyright 2025 Vercel, Inc.
#   Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
#   with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
#   Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
#   on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the License for
#   the specific language governing permissions and limitations under the License.
"""

HEAD = """\
# fx 0.0.16 (vercel-labs/fx, tag v0.0.16, commit 481104fd; the release binary fx-linux-x86_64.tar.gz, sha256
# f0fb822c…0599, `fx` sha256 b8670dcc…6cae) as Harbor 0.27.0's `fx` adapter starts it: `fx ask --yolo --json --
# <task>` with FX_PROVIDER=runtime (a configured openai-chat-completions provider, base URL through Mouseion's
# forwarder), FX_MODEL=kit.glm-5.3-flash, no effort (fx's Chat Completions writer has none). Generated by
# checks/build_yaml.py from the binary's own requests (research/fx-versions/).
#
""" + LICENCE + """#
# What the model receives, in fx's order (wire.py writes the body by hand, as fx's Zig writer does): the prompt below as
# the first `system` message; six more `system` messages, never merged (hooks fx-web-search … fx-language); the task as
# the `user` message; then the replies (content `null` without text, the provider's reasoning fields as received) and
# the tool messages.
spec: harness/0.7.7
name: fx-0.0.16
# Filled by the engine in the hooks' `with.text` when they fire (Fausth 0.7.2, §2.1; NOTES.md gap 2): the workspace root (fx's workspace discovery; the cwd under Harbor), `uname -r`, the shell path
# ($SHELL, else /bin/bash), the UTC date at the turn's start, the git lines (`git_branch: <b>` when the workspace is
# in a repository, a line block (§2.1), then GIT_STATE: `git_worktree: unknown|dirty` and GitHub remote lines). Paths are written with fx's scalar
# escaping (model_context_encoding.writeScalar), which leaves ordinary paths as they are.
host_values: [WORKSPACE_ROOT, KERNEL_RELEASE, SHELL_PATH, DATE_UTC, GIT_BRANCH, GIT_STATE]
# fx keeps the streamed argument text and sends it back unchanged (chat_completions_protocol.zig); a text that isn't
# JSON goes back as `{}` (session_json.zig), as Fausth does; a call fx repairs goes back repaired (hook fx-args).
argument_text: as_sent
# fx checks no JSON schema: each tool decodes its own arguments and answers in its own words (Fausth 0.7.3 §8;
# NOTES.md gap 4).
check_arguments: none
# src/builtins/system_prompt.md as the binary sends it. No host values.
"""

TEXTS = """\
# fx's own wording. An unknown tool (core/tooling/tool_runtime.zig). Arguments that aren't JSON: fx's failure JSON
# (tool_result_errors.zig toolExecutionFailureJson: failure truncated|syntax_error, received_bytes, error_offset), which
# the runner's reader gives whole as `parse_error`.
texts:
  unknown_tool: "Unsupported tool: {tool}"
  malformed_arguments: "{parse_error}"
  tool_error: "{error}"
"""

HANDLERS = """\
handlers:
  fx_reply:
    description: >-
      fx's check of a reply without tool calls (orchestrator.zig): after `silent_steps` tool steps in a row without
      text, a reply without text (whitespace only) is answered once per turn with `retry`: `prompt` as a plain user
      message (`wrap: false`), the reply kept when it carried provider reasoning (`keep_reply`), else dropped.
  fx_args:
    description: >-
      fx's argument repairs before a call is admitted (orchestrator.zig normalized_terminal_request_arguments,
      normalized_subagent_request_arguments, shell.zig inferAction): an exact {"request": {…}} is unwrapped, and a
      shell call without `action` gets the one action its fields fit, first; `modify` with `shown: modified` and the
      text fx's writer gives (compact, fields in order), which later requests show.
  fx_loop_stop:
    description: >-
      fx's repeated shell failure stop after a batch (orchestrator.zig): a failed shell call (by its output)
      repeating the stored arguments of a failed shell call of the previous batch ends the run before the next
      request (`end`); else `allow`.
"""


def hooks_yaml(child: bool) -> str:
    lang = "" if child else f"""\
  - id: fx-language
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {block(language, 8)}"""
    return f"""\
hooks:
  # fx's instruction lane (gateway messages before the conversation, prompt-assembly.md): after the prompt, each its
  # own `system` message: a context message of role `system` without a group (Fausth 0.7.2, §5.4; NOTES.md gap 1).
  # The web_search tool's guidance: not a function tool on a configured Chat Completions provider.
  - id: fx-web-search
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {q(web)}
  # Project rules: fx reads AGENTS.md only below $HOME; Harbor's /app is not below /root, so none are loaded.
  - id: fx-project-instructions
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {block(project, 8)}  # The MCP server list (Harbor configures none).
  - id: fx-mcp
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {block(mcp, 8)}  # The turn's runtime context (stored with the turn; later changes come as <fx-context-update> blocks
  # appended to a tool result or user message, never as a new system message: NOTES.md gap 6).
  - id: fx-turn-context
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {block(turn_t, 8)}  # The permission note for `--yolo`.
  - id: fx-permissions
    on: session_start
    run: core_context
    with:
      message: {{role: system}}
      text: {q(perms)}
{lang}  # A reply without text after silent tool steps (orchestrator.zig: "injecting continuation").
  - id: fx-reply
    on: post_response
    run: fx_reply
    with:
      silent_steps: 2
      prompt: "Summarize what you just did."
  # Argument repairs (NOTES.md gap 5): shell, subagent and read_tool_result; `allow` for every other tool.
  - id: fx-args
    on: pre_check
    run: fx_args
  # fx's loop stops after a batch (SPEC-DIFF F5), before the next request. A third batch in a row whose calls all had
  # malformed arguments (max_consecutive_malformed_argument_batches, per turn): an end rule (Fausth 0.7.4 §5.5).
  - id: fx-malformed-stop
    on: pre_request
    run: core_end
    when: {{streak: steps, where: {{malformed: true}}, since: "@turn", min: 3}}
    with: {{text: "Repeated malformed tool arguments stopped the agent loop."}}
  # A failed shell call repeating one of the previous batch's (Fausth 0.7.3 `end` on `pre_request`).
  - id: fx-loop-stop
    on: pre_request
    run: fx_loop_stop
"""


LIMITS = """\
# fx ask under Harbor: no step limit (FX_MAX_AGENT_STEPS unset: 0, unbounded), no tool-call limit.
limits:
  max_steps: 1000000
  max_tool_calls: 1000000
"""


CHECK = "--check" in sys.argv


def write(name: str, text: str, child: bool) -> None:
    d = yaml.safe_load(text)
    assert d["prompt"] == base
    by = {h["id"]: h for h in d["hooks"]}
    want = {"fx-web-search": web, "fx-project-instructions": project, "fx-mcp": mcp, "fx-turn-context": turn_t,
            "fx-permissions": perms}
    if not child:
        want["fx-language"] = language
    for k, v in want.items():
        assert by[k]["with"]["text"] == v, k
    order = [h["id"] for h in d["hooks"] if h.get("on", h.get(True)) == "session_start"]  # PyYAML reads `on` as true
    assert order == list(want), order
    shown = [t for t in tools if not (child and t["function"]["name"] == "subagent")]
    for t in shown:
        f = t["function"]
        assert d["tools"][f["name"]]["description"] == f["description"]
        assert json.dumps(d["tools"][f["name"]]["input"]) == json.dumps(f["parameters"])
    assert list(d["tools"]) == [t["function"]["name"] for t in shown]
    if CHECK:
        same = (ENTRY / name).read_text() == text
        print(f"  {name}: {'as generated; every text read back equal' if same else 'DIFFERS from what build_yaml.py generates'}")
        if not same:
            raise SystemExit(1)
        return
    (ENTRY / name).write_text(text)
    print(f"{name} written ({len(text)} bytes); every text read back equal")


def main() -> None:
    main_text = HEAD + f"prompt: {block(base, 2)}" + tools_yaml() + TEXTS + HANDLERS + hooks_yaml(False) + LIMITS
    write("harness.yaml", main_text, False)
    child_head = HEAD.replace("name: fx-0.0.16", "name: fx-0.0.16-subagent-run").replace(
        "# What the model receives,", "# The child of a `subagent` call with action `run` (core/subagent/): the parent's prompt, its first five\n"
        "# context messages (no language control) and its tools without `subagent`; its user message is the call's `task`.\n"
        "# Loaded by run.py for the subagent binding (§13.1). Otherwise as harness.yaml:\n# What the model receives,")
    child_text = child_head + f"prompt: {block(base, 2)}" + tools_yaml(("subagent",)) + TEXTS + HANDLERS + hooks_yaml(True) + LIMITS
    write("subagent-run.yaml", child_text, True)


if __name__ == "__main__":
    main()
