"""Writes harness.yaml from Prime Agent 0.10.5's own texts as the research captured them from the shipped binary
(research/prime-agent-versions/: system-prompt-0.10.5.txt, tools-0.10.5.json, first-messages-0.10.5.txt).
harness.yaml is the file of record; the static check compares it with fresh captures of the binary.

    .venv/bin/python -I harnesses/prime-agent/0.10.5/checks/build_yaml.py      (needs PyYAML)

Every string is then read back through PyYAML and compared with its source.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parent
R = ENTRY.parents[2] / "research" / "prime-agent-versions"

prompt = (R / "system-prompt-0.10.5.txt").read_text()
assert prompt.endswith("\n")
prompt = prompt[:-1]  # the research writer added the line break; the message ends at "later cells."
prompt = prompt.replace("Current date: ${DATE}", "Current date: ${UTC_DATE}")
prompt = prompt.replace("Conversation log: ${HOME}/.prime/agent/sessions/${SESSION_ID}.jsonl",
                        "Conversation log: ${SESSION_DIR}/${SESSION_ID}.jsonl")
anchor = "(this is a uv-managed venv with no pip module).\n\nThe following skills provide"
assert prompt.count(anchor) == 1
# pi's "# Project Context" block (system_prompt.rs project_context_section), only with context files (AGENTS.md,
# CLAUDE.md in the cwd and its ancestors): a paragraph block (spec §2.1 step 1)
prompt = prompt.replace(anchor, anchor.replace(
    "\n\nThe following",
    "\n\n${if CONTEXT_FILES}\n# Project Context\n\nProject-specific instructions and guidelines:\n\n${CONTEXT_FILES}\n${end}"
    "\n\nThe following"))
assert prompt.count("$") == prompt.count("${"), "a bare $ needs no escape, but check"

tools = json.loads((R / "tools-0.10.5.json").read_text())
assert len(tools) == 1 and tools[0]["function"]["name"] == "python_repl" and tools[0]["function"]["strict"] is False
fn = tools[0]["function"]

first = (R / "first-messages-0.10.5.txt").read_text().split("\n")
digest = json.loads(first[2])["content"][0]["text"]
assert digest.startswith("[harness-digest]\n\n") and "${" not in digest


def q(s: str) -> str:
    """A YAML double-quoted scalar (JSON's string syntax is valid YAML)."""
    return json.dumps(s, ensure_ascii=False)


def block(text: str, indent: int) -> str:
    """A YAML block literal of `text`: `|-` (no final line break)."""
    pad = " " * indent
    assert "\t" not in text and not text.startswith(" ") and not text.endswith("\n")
    assert all(line == line.rstrip(" ") for line in text.split("\n"))
    return "|-\n" + "\n".join((pad + line) if line else "" for line in text.split("\n")) + "\n"


def schema_yaml(v, indent: int) -> str:
    """The input schema as YAML flow-free block mappings, members in the original order (§1 member order)."""
    pad = " " * indent
    out = []
    for k, x in v.items():
        if isinstance(x, dict):
            out.append(f"{pad}{k}:\n" + schema_yaml(x, indent + 2))
        elif isinstance(x, list):
            out.append(f"{pad}{k}: [{', '.join(q(i) for i in x)}]\n")
        else:
            out.append(f"{pad}{k}: {q(x)}\n")
    return "".join(out)


HEAD = """\
# Prime Agent 0.10.5 (github.com/PrimeIntellect-ai/prime-agent, tag v0.10.5, commit
# 033eea1705c5ae953fe7cd7a5e7e7c45317e0dfe; release archive prime-agent-0.10.5-linux-x64.tar.gz, sha256
# b9f653f4c32e83a2270f0b52edea6a72c7bdbd1f7b5c3e64c55e75157094f3b3), rebuilt as a Fausth harness.
# Copyright (c) 2025-2026 Prime Intellect Ltd., MIT license; "This software is a port of the Prime Agent TypeScript
# product, originally Copyright (c) 2025 Mario Zechner, used under the MIT License." The prompt, tool and message
# texts below are Prime Agent's.
#
# Scope: `prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high "<task>"` (print mode,
# no daemon) with a custom `openai-completions` provider from ~/.prime/agent/models.json (no `compat`), a fresh
# home (empty continual-harness state, no user settings, skills or model-prompts.toml), the 10 visible bundled
# skills, a text-only model. Under those conditions the system prompt (sent as `developer`, wire.rs) is the text
# below. The model id decides model_prompts.toml's additions: `kit.glm-5.3-flash` matches none (`glm-5.3*` would add
# bash-over-subprocess.md), so none is here (the user's decision, overnight item 25).
#
# Host values, filled when the file is loaded (spec §2.1), from the first request in replay (main.rs):
#   ${INSTALL_DIR}    where the release archive is unpacked (the bundled skills' SKILL.md paths)
#   ${UTC_DATE}       Prime's "Current date": today in UTC, YYYY-MM-DD (not the standard DATE, a local date)
#   ${CWD}            the working directory
#   ${SESSION_DIR}    the session directory (~/.prime/agent/sessions unless --session-dir)
#   ${SESSION_ID}     the session id, a fresh UUIDv7 per run: no two runs share a system prompt
#   ${CONTEXT_FILES}  pi's context files, "## <abs path>\\n\\n<text>" joined with "\\n" ("" without any)
#
# Prime Agent keeps pi 0.74.0's request path (wire.rs) and argument text: earlier calls go back as the parsed (or
# repaired) arguments written again in the model's member order, Fausth's `model_order` (spec §9.4).
spec: harness/0.7.8
name: prime-agent-0.10.5
host_values: [INSTALL_DIR, UTC_DATE, SESSION_DIR, SESSION_ID, CONTEXT_FILES]

# Prime has no step, call or wake limit: a run goes on until the model answers without calls and nothing is queued.
limits: {max_steps: 100000, max_tool_calls: 100000, max_continues: 100000}

# Prime checks the arguments itself (Fausth 0.7.3 §8; SPEC-DIFF P5): after coercing them, its own validator (serde
# integers: 5.0 fails); the `arguments` pre_check hook below rejects a call it refuses with Prime's whole message
# ("Validation failed for tool …", its "  - <path>: <message>" lines and serde_json's pretty form of the arguments).
check_arguments: none

# Prime's own words (pa-agent: agent_loop/tool_call.rs, validation.rs), all shown as plain text. A text that isn't
# JSON never reaches the engine's malformed text: Prime's stream parser repairs it (the `arguments` pre_check hook).
texts:
  unknown_tool: "Tool {tool} not found"
  malformed_arguments: "Validation failed for tool \\"{tool}\\":\\n  - root: Required property 'code' is missing\\n\\nReceived arguments:\\n{}"
  tool_error: "{error}"
"""

HANDLERS = """
handlers:
  pa_arguments:
    description: >-
      Prime's argument pipeline and its own check (pa-ai json_parse.rs parse_streaming_json, pa-agent
      validation.rs coerce and validate_tool_arguments): the model's text is read by a partial-JSON parser that repairs unclosed strings,
      objects and arrays (`{"code": "print(1)"` runs `print(1)`), anything that isn't an object becomes {}, and
      values are coerced to the schema's types (`"code": 5` runs `5`). Repaired arguments go back as written again
      (shown: modified); coerced ones keep the model's text (shown: model); arguments Prime's validator refuses
      get its message (reject).
  pa_steer:
    description: >-
      Harness messages steered into a running turn (pa-core bash_notices.rs, one per request, QueueMode
      OneAtATime): a detached `bash()` that finished (`[bash-done pid:N exit:M]\\n\\nCommand: "<cmd>"`) reaches the
      model as a user message of its own after the tool results. The host knows them (live: the kernel; replay:
      the recording).
  pa_wake:
    description: >-
      The same notices after the model's final answer: Prime waits for live background commands and resumes the run
      with the notice (TS resumeIfIdle), so the model is asked again.
  pa_reply:
    description: >-
      A reply that failed (an HTTP error, a stream that broke off, a finish reason Prime counts as an error) ends
      the run: print mode doesn't retry (auto_retry.rs runs only in the daemon). The turn boundary's post-run work
      (pa_boundary's) still runs: Prime's print mode settles the turn either way.
  pa_boundary:
    description: >-
      Prime's turn boundary after the run settles (pa-cli print_boundary.rs, run_at_settled_turn and disposal):
      threshold compaction when the context passes min(max(0.95 W, keepRecent + 2 reserve + 1), W - maxTokens -
      max(reserve, 4096)) (167,232 for 200,000/16,384): pi's cut (keepRecentTokens 20,000) and one or two summary
      requests (history, split-turn prefix; compaction_exec.rs texts); after a compaction the automatic /refine
      review request, and the /refine request when the review approves. Nothing reads the new history: the process
      exits, so the requests are side requests of the host.
"""

HOOKS = """
hooks:
  # The harness digest (pa-core harness_digest.rs): a custom message before the task, rendered as a user message of
  # one text part; on a fresh home the empty state below (Fausth 0.7.2 context message, §5.4; its own group, so the
  # message carries `parts` and the hooks' `context` tells it from the task).
  - id: harness-digest
    on: session_start
    run: core_context
    with:
      message: {role: user, group: digest}
      text: %s
  - id: arguments
    on: pre_check
    match: python_repl
    run: pa_arguments
  - id: harness-messages
    on: pre_request
    run: pa_steer
  - id: failed-reply
    on: post_response
    run: pa_reply
  - id: wake
    on: stop
    run: pa_wake
  - id: turn-boundary
    on: stop
    run: pa_boundary
"""

TOOLS = f"""
# One tool. Prime's own answers come from its Python kernel (CPython 3.11, prime-agent-runtime): the cell's stdout and
# stderr, then the last expression's repr; tracebacks as Python prints them (`File "<cell-N>"`, a session-wide cell
# counter); stdout, stderr and the value each capped at 65,536 characters (head 3/4 and tail 1/4 around
# "\\n[... N chars omitted ...]\\n"). `await bash(cmd)` waits at most 1 s and returns BashResult(…, duration=…) or a
# running snapshot; the command's end arrives later as a [bash-done] harness message (pa_steer, pa_wake).
tools:
  python_repl:
    description: {q(fn["description"])}
    input:
{schema_yaml(fn["parameters"], 6)}"""

text = HEAD + "\nprompt: " + block(prompt, 2) + TOOLS + HANDLERS + (HOOKS % q(digest))
(ENTRY / "harness.yaml").write_text(text)

back = yaml.safe_load(text)
assert back["prompt"] == prompt
assert back["tools"]["python_repl"]["description"] == fn["description"]
assert json.dumps(back["tools"]["python_repl"]["input"]) == json.dumps(fn["parameters"])
assert back["hooks"][0]["with"]["text"] == digest
print(f"harness.yaml: {len(text)} bytes, prompt {len(prompt)} chars, digest {len(digest)} chars")
