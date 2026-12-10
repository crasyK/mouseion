# OpenHands (Software Agent SDK 1.64.1): the model-facing layer

Research for Mouseion's round 4, part 2 (brief `docs/briefs/new-entry.md`, Phase 1 only), done 2026-11-26 from
source. Scope: what OpenHands sends to the model endpoint (and anywhere else) in a headless single-task run as Harbor
0.27.0 starts it, Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. Nothing was committed; no model was
called; the only commands that ran were my own scripted, harmless ones (`pwd`, `ls`, `echo`, `seq`) in a scratch
workspace, never a model's.

## Which OpenHands: three packages, two Harbor adapters

"OpenHands" is now three things, and only one of them is the agent:

| What | Latest (2026-11-26) | What it is |
|---|---|---|
| `OpenHands/OpenHands` | `v1.46.0` (2026-11-25), commit `fd196a23d39d6e03352a2773b0350a3aeaa69145` | **Agent Canvas**, a TypeScript/Electron front end (npm `@openhands/agent-canvas`) that drives agent servers. No Python agent in the repo any more (no `openhands/` package, no `enterprise/` directory). Not a harness to rebuild. |
| PyPI `openhands-ai` | 1.11.0 (2026-07-09), last upload | the old app server; its wheel no longer contains `openhands/core/main.py` (the V0 `CodeActAgent` entry point); it depends on `openhands-sdk==1.34.0` |
| `OpenHands/OpenHands-CLI` (PyPI `openhands`) | 1.16.0 (2026-05-08), pins `openhands-sdk==1.21.0` | the V1 CLI with `openhands --headless -t`; README since 2026-08: "**This project is no longer actively maintained.**" |
| `OpenHands/software-agent-sdk` (PyPI `openhands-sdk`, `openhands-tools`, `openhands-agent-server`) | **v1.64.1** (2026-11-25) | the agent: `openhands.sdk.Agent` with `TerminalTool`, `FileEditorTool`, `TaskTrackerTool`, the successor of V0's `CodeActAgent` (`execute_bash`/`str_replace_editor` survive as aliases, `tool-results.md` §6) |

Harbor 0.27.0 has two adapters:

- **`openhands`** (`openhands.py`): installs `openhands-ai` (latest, `==<version>`, or `git+https://github.com/
  All-Hands-AI/OpenHands.git@<git_version>`) on Python 3.13 and runs `python -m openhands.core.main --task=…` with
  `RUNTIME=local`: the **V0 CodeActAgent** path. With today's `openhands-ai` 1.11.0 that module does not exist, so the
  adapter's own install check (`python -m openhands.core.main --version`) fails; it only works pinned to an old V0
  release or commit. It does not run the current agent.
- **`openhands-sdk`** (`openhands_sdk.py` + `openhands_sdk_runner.py`): installs `openhands-sdk` and
  `openhands-tools` (and `fastapi`) into `/opt/openhands-sdk-venv` on Python 3.12 and runs **Harbor's own runner
  script**, which builds the SDK's `Agent` (terminal, file editor, task tracker) and a local `Conversation`.

**This research follows `openhands-sdk`**, the adapter that runs the current agent. Note that the agent is then put
together by Harbor's script, not by an OpenHands entry point; it differs from OpenHands's own default agent
(`openhands.tools.preset.default.get_default_agent`, which the CLI and agent server use) in two ways: **no condenser**
and no `system_prompt_kwargs={"cli_mode": …}` (`harbor.md` §4).

## Version (for the user to confirm or move)

Not on the Harness Leaderboard; **pinned: SDK v1.64.1**, the latest release on 2026-11-26 (`--ak version=1.64.1`).

| What | Value |
|---|---|
| Tag | `v1.64.1` → commit `5f1430ebbec30747efe0d0e5e041fb7be36d782e` ("Release v1.64.1 (#7141)", 2026-11-25 13:05 +0100) |
| `openhands_sdk-1.64.1-py3-none-any.whl` | sha256 `ab4c18cb62ea7de8845ade2149bf2c1caeeba68458c98996bb300bc7d9182e5b` (2026-11-25 12:27 UTC) |
| `openhands_sdk-1.64.1.tar.gz` | sha256 `c55810adb95a567608f1cc7bcc61a07d1cdd13dbb01fbe6865d303879ee7671f` |
| `openhands_tools-1.64.1-py3-none-any.whl` | sha256 `1d7f707cc737eead284a021e51572e2cc9453576af6d8427a1e36f45daade96a` |
| `openhands_tools-1.64.1.tar.gz` | sha256 `50363cbbd0fda6acb97b5142381fe03e115a158893189cf785f258c55c70dd5b` |
| Wheels vs tag | `openhands-sdk/openhands/sdk` and `openhands-tools/openhands/tools` at the tag equal the installed packages except their `AGENTS.md`/`README.md` files |
| Cadence | 1.61.0 (11-09) … 1.64.0 (11-24), 1.64.1 (11-25): about two releases a week; a later one is likely by the run |
| Harbor 0.27.0 wheel | sha256 `79c4eea06e02229e36d85a584b447c907f936b52c02368ded9d0a1bb27bd3a00`; runner script `harbor/agents/installed/openhands_sdk_runner.py` (490 lines) |

## LiteLLM and the OpenAI SDK

`openhands-sdk` 1.64.1 requires `litellm>=1.108.3,<1.109` (comment: "1.109 changes zero-usage cost accounting"),
`httpx[socks]>=0.28.1`, `fastmcp>=4.2.0,<5`, `lmnr>=0.7.60,<0.8.0`, `tenacity>=9.1.2`; openai is unpinned. Harbor's
`uv pip install openhands-sdk==1.64.1 openhands-tools==1.64.1 fastapi` takes the newest that fit. Resolution used
here (`uv pip install --exclude-newer 2026-11-26T00:00:00Z …`, Python 3.12.13): **litellm 1.108.18** (released
2026-11-25 21:07 UTC), **openai 2.54.0**, httpx 0.28.1, pydantic 2.14.4, tiktoken 0.14.0, fastmcp 4.2.6,
lmnr 0.7.67, libtmux 0.68.0, tenacity 9.1.4, fastapi 0.165.0 (182 packages).

What this does to the bytes:

- The SDK builds the **message list itself** (`Message.to_chat_dict`), so LiteLLM's re-sending of provider messages
  (mini-swe-agent's gap 7) does not apply; LiteLLM and the OpenAI SDK only order the top-level keys and write the
  body: `{"model","messages","max_completion_tokens","tools","prompt_cache_key"}` with litellm 1.108.18 + openai
  2.54.0 (compact, UTF-8, non-ASCII as is: `json.dumps(body, separators=(",", ":"), ensure_ascii=False)` reproduces
  every captured body). mini-swe-agent saw `model` first with 1.111.0 and `messages` first with 1.103.5; 1.108.18
  puts `model` first, like 1.111.0. A litellm 1.108.19+ released before the run could differ: **the wrapper should
  freeze the resolution** (`harbor.md` §5).
- LiteLLM's model metadata decides features: for `openai/kit.glm-5.3-flash` it knows nothing, so the SDK sends no
  `reasoning_effort` (`request-assembly.md` §4) and no sampling parameters, and it caps output at 16,384 tokens.
- LiteLLM fetches its cost map from GitHub (two or three times per run, `side-calls.md` §2).

## License

MIT (`LICENSE` in `software-agent-sdk` at the tag; the wheels carry no licence metadata). Copying or quoting the
SDK's prompts, tool texts or logic requires this notice:

```text
MIT License

Copyright (c) 2026 OpenHands contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The OpenHands (Agent Canvas) repo is MIT too ("Copyright © 2025 OpenHands contributors"; the survey's "outside
`enterprise/`" no longer applies: there is no `enterprise/` directory at v1.46.0). Harbor (and its runner script,
which a Mouseion runner would follow) is Apache-2.0; LiteLLM is MIT.

## Files

| File | What |
|---|---|
| `harbor.md` | both adapters, what each installs and runs (captured), environment, what Mouseion's wrapper must change |
| `prompt-assembly.md`, `system-prompt-1.64.1.txt`, `system-prompt-1.64.1-dynamic.txt` | the system message (two text parts: the static prompt from the section registry, and a dynamic part with the date and any skills); host values |
| `tools-1.64.1.json` | the four tools as sent (`terminal`, `file_editor`, `task_tracker`, `finish`), in order, `${CWD}` for the working directory |
| `request-assembly.md`, `example-request-1.64.1.json` | body keys and order, no streaming, `max_completion_tokens`, `prompt_cache_key`, messages as content parts, how replies and tool calls are written back (the argument text), reasoning, retries, headers |
| `tool-results.md` | terminal output (PS1 metadata, escape codes, 10,000-line scrollback, 30,000-character cut), file editor and task tracker texts, error texts, the alias and repair rules, nudges |
| `side-calls.md` | none to the endpoint under Harbor; the cost-map fetches; the condenser's request (not under Harbor) |
| `compaction.md` | none under Harbor; OpenHands's own `LLMSummarizingCondenser` for reference |
| `memory.md` | none between trials; skills, `SOUL.md`, `AGENTS.md` and what Harbor's runner loads |
| `drivers/` | the offline drivers and scenarios (below) |

## Drivers (offline)

`drivers/oh_drive.py` runs **Harbor 0.27.0's `openhands_sdk_runner.py` unchanged** (`runpy`, as `__main__`) with
the environment Harbor's adapter sets (captured, `harbor.md` §3: `LLM_MODEL`, `LLM_BASE_URL`, `LLM_API_KEY`,
`LLM_REASONING_EFFORT=high`, `LLM_CONFIG={"api_mode": "chat"}`, `SKILL_PATHS`, …) in a scratch `HOME` and workspace,
in a uv venv with the resolution above, under `python -I` and `strace -f -e trace=connect -e
inject=connect:error=ENETUNREACH`. `drivers/netstub.py` refuses DNS and connects from Python and answers model
requests through httpx's transport from the scenario (OpenAI-style JSON, `reasoning_content` included). Two
deliberate changes: tmux is reported unavailable (the strace block also refuses tmux's Unix socket; Harbor's
`openhands-sdk` install adds no tmux, so a container without it gets the same subprocess backend), and, in the
`condense` scenario only, OpenHands's own `LLMSummarizingCondenser` is added to the agent (not Harbor's behaviour).
Scenarios (`drivers/scenarios/`):

| Scenario | What it exercises | Requests |
|---|---|---|
| `first` | Terminal-Bench regex-log, empty workspace; source of `system-prompt`, `tools` and the first request | 1 (the default `finish` ends it) |
| `loop` | terminal (`pwd && ls -la`), file_editor view, two parallel calls (failing `ls`, task_tracker plan), the alias `bash`, broken JSON, a missing field, file create, 40,000 lines of output, `str_replace`, a text-only reply that ends the run | 10 |
| `args` | argument text: compact model JSON with odd key order and `ü`, a list sent as a string, an unknown tool, a reasoning-only reply (nudge), string-typed booleans/numbers, the `str_replace_editor` alias without `command` | 7 |
| `ctx` | a skill in `~/.agents/skills`, `~/.openhands/SOUL.md`, `AGENTS.md` and `.openhands/microagents/` in the workspace | 1 |
| `condense` | OpenHands's default condenser class with `max_size=10, keep_first=2` (not Harbor's runner) | 11 (2 summaries) |
| `retry` | two HTTP 500s, then success | 3 identical bodies |
| `errors` | file_editor failures (no match, create over a file, missing path, relative path), directory view, empty task list, a failing command | 8 |
| `effort` | `LLM_CONFIG` with `capability_overrides: {supports_reasoning_effort: true}` | 1 (`reasoning_effort` sent) |

`drivers/harbor_capture.py` (shared with Aider's research) builds both Harbor adapters through
`AgentFactory.create_agent_from_config` and records what they would execute.

## Findings in one paragraph

Under Harbor's `openhands-sdk` adapter, OpenHands sends one **unstreamed** `POST /v1/chat/completions` per step and
nothing else to the endpoint: body `{"model","messages","max_completion_tokens":16384,"tools","prompt_cache_key"}`
(the key a random UUID per conversation, also sent as `x-litellm-session-id`, with `http-referer` and `x-title:
OpenHands` headers). Every message's content is a **list of text parts**; the system message has two: a 15.9 KB
static prompt assembled from a section registry (`<SOUL>`, `<ROLE>`, `<MEMORY>`, … `<SECURITY_RISK_ASSESSMENT>`,
`<PROCESS_MANAGEMENT>`) and a dynamic part with `<CURRENT_DATETIME>` to the minute (and skills, if any). The task is
the only user message. Four tools in order — `terminal`, `file_editor` (its description embeds the working
directory), `task_tracker`, `finish` — each with an added `summary` parameter and, except `finish`, `security_risk`. Replies go back as
`{content parts?, role, tool_calls}` with **reasoning dropped**; each call's argument text is **re-serialised by
Python's `json.dumps`** (`", "`/`": "` separators, `\uXXXX` escapes, the model's key order) **after the SDK's
repairs** (aliases `bash`→`terminal`, `str_replace_editor`→`file_editor` with an inferred `command`, list/dict
arguments sent as strings decoded), except that a call that fails keeps the model's raw text, and unparseable JSON
is replaced by `{"_openhands_malformed_tool_call": true, "error": …}`. Tool results are `{content parts, role: tool,
tool_call_id, name}`; terminal output carries PS1-derived lines (`[The command completed with exit code N.]`,
`[Current working directory: …]`, `[Command finished with exit code N]`) and, from the subprocess backend, `ESC[?2004l`/
`ESC[?2004h` bracketed-paste codes. A reply with only text ends the run; a reply with neither text nor calls gets the
user nudge "Your last response did not include a function call or a message. Please use a tool to proceed with the
task."; `finish` ends the run. Retries (5, waits 8–64 s) re-send the identical body. No compaction under Harbor
(the runner sets no condenser), no memory, no side calls to the endpoint, effort not sent for this model.

## Not verified

- No live run against KIT: in particular whether KIT accepts content-part lists for every role (OpenHands uses the
  string serializer only for model names matching `glm*` etc.; `kit.glm-5.3-flash` does not match, `request-assembly.md`
  §3) and `prompt_cache_key`, and what KIT's unstreamed answer with reasoning looks like (the SDK reads
  `reasoning_content` and drops it either way).
- The tmux backend's output text (Terminal-Bench images that have tmux would use it; its PS1 handling is shared, its
  escape codes may differ).
- The stuck detector's paths (nudges after repeated identical errors, `STUCK` end), read from source only.
- MCP and browser tools (off under Harbor); `openhands-agent-server` and Agent Canvas (not in this path).
- Which `datetime` the container's zone gives (local wall-clock time of the container, usually UTC).

## Rebuild notes

What will be hard for a Fausth rebuild, in order of weight:

1. **A third argument-text form, and one that depends on the call's outcome.** A valid call's arguments go back as
   Python `json.dumps(args)` — not `model_order` (ECMAScript, compact) nor `sorted_ascii` (sorted, compact) — taken
   *after* the SDK's repairs; a call that fails validation or names an unknown tool goes back with the model's raw
   text; unparseable JSON is replaced by a marker object. Fausth §9.4's set is closed: this needs a SPEC-DIFF entry
   (proposed row 1 below) and touches gaps.md rows "Argument text as the model sent it" (mini M3: raw text) and
   "Repair arguments before the schema check" (now 4 harnesses; here, unlike OpenCode O2, the repair **does** reach
   the argument text).
2. **Tool-name aliases and call rewrites:** `bash`, `command`, `execute`, `execute_bash` → `terminal`;
   `str_replace`, `str_replace_editor` → `file_editor` with `command` inferred and inserted first; `git`/`reset` →
   `terminal` with the command prefixed; a malformed name like `str_replace </parameter` cut to its identifier; an
   unknown `grep` call or an argument-less call named like a shell command (`_maybe_rewrite_as_terminal_command`) →
   `terminal`. The rewritten name and arguments go back to the model. gaps.md row "Tool-name aliases" (Hermes D3, OpenCode O1; **now 3
   harnesses**).
3. **Messages as content-part lists, system as two parts** (static + dynamic), tool messages with `name`, assistant
   content omitted when empty but kept as `""` on a reasoning-only reply: wire work, custom. The dynamic part's date
   (to the minute) and the file editor's working directory are host values (gaps.md row "Host values in the
   prompt", 6 harnesses with Aider and OpenHands, here also in a tool description as OpenCode's `${YEAR}`).
4. **Reply handling:** reasoning-only or empty reply → kept as `{"content":"","role":"assistant"}` plus a user nudge
   (unwrapped); text-only reply → run ends; `finish` → run ends; the stuck detector can add an unwrapped user nudge
   or end the run (`STUCK`). gaps.md rows "A hook on the reply before its calls run" (5 harnesses with OpenHands, 6 with Aider), "A hook's user
   text without the wrapper", "A decision that ends the run" (`finish` ends the run from a tool, as mini's submit:
   now 3 harnesses).
5. **Per-run random value in the body:** `prompt_cache_key` = the conversation UUID (and the same in a header). The
   host supplies it (replay: from the recording). New row (proposed row 2).
6. **Terminal results:** the PS1 JSON protocol, scrollback of 10,000 lines (`[Previous command outputs are
   truncated. Showing the last N lines of the output below.]`), a 30,000-character middle cut with `<response
   clipped><NOTE>…</NOTE>`, soft timeouts (exit code -1 with the "You may wait longer…" text). Tool-pack work.
7. Not under Harbor but OpenHands's own default: the **condenser** puts the summary as an extra text part of the
   first user message (keep_first events kept, events rendered with `str(event)`), gaps.md row "Compaction shapes
   beyond…" (now 3 harnesses if the user counts this configuration).

**Proposed new rows** (not written into `docs/gaps.md`):

| Need | OpenHands SDK 1.64.1 | Stand-in meanwhile | Proposal |
|---|---|---|---|
| Argument text as Python's default `json.dumps` of the repaired arguments, per outcome (valid → re-dumped; failed → raw; unparseable → marker JSON) | `normalized_tool_call.arguments = json.dumps(arguments)`; `_emit_tool_error` | host wire rewrites `args_text` from its own record of the outcome | a third closed form `python_dumps` (`json.dumps(obj)`: `", "`/`": "`, ASCII escapes, member order) plus `pre_check` `modify` with `args_text` for the failure cases |
| A per-run random value the harness puts in every request body | `prompt_cache_key` (conversation UUID) | host adapter field | none (host value); list it so every adapter has a place for it |
| Content as part lists; one system message of several parts | `Message.to_chat_dict` with list serializer | host wire | none (custom); note the static/dynamic split as a prompt concept if a second harness splits its system prompt for caching (pi? Claude Code?) |

## For the user

1. **Which adapter:** `openhands-sdk` (current agent; Harbor's runner) rather than `openhands` (V0 `CodeActAgent`,
   which no longer installs from PyPI). Recommended; the alternative would be pinning the legacy adapter to an old V0
   release (e.g. 0.x) to compare with the old agent.
2. **Version:** SDK 1.64.1 (latest, 2026-11-25). The SDK releases about twice a week; recommend pinning 1.64.1 with
   `--ak version=1.64.1` and freezing the dependency resolution (`--exclude-newer 2026-11-26T00:00:00Z`, as mini's
   wrapper does) so litellm stays 1.108.18.
3. **Harbor's runner is not OpenHands's default agent:** no condenser (a long trial ends with a context-window error
   instead of summarising), no `cli_mode` setting (the security-risk text already defaults to the CLI wording), skills
   only from user directories, workspace `AGENTS.md` not loaded. Options: (a) rebuild what Harbor runs (recommended:
   it is what a Harbor recording shows); (b) a wrapper that builds `get_default_agent(llm, cli_mode=True)` (with
   condenser), a different harness configuration.
4. **Reasoning effort is not sent** for `openai/kit.glm-5.3-flash`: the SDK sends `reasoning_effort` only for models
   its capability table or LiteLLM marks as supporting it. To send `high`: `--ak config='{"capability_overrides":
   {"supports_reasoning_effort": true}}'` with `--ak reasoning_effort=high` (Harbor passes `config` to the SDK's `LLM`
   via `LLM_CONFIG`). Checked offline (`effort` scenario): the body becomes `{"model","messages",
   "max_completion_tokens","tools","reasoning_effort":"high","prompt_cache_key"}`. Recommend doing so, since the run
   plan says effort high; the conservative alternative is as shipped (no key).
5. **`max_completion_tokens: 16384`** is sent on every request (the SDK's cap for a model of unknown output limit);
   GLM's long reasoning could hit it. As shipped; `config` could raise `max_output_tokens`.
