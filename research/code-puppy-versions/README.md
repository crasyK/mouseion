# Code Puppy: the model-facing layer (round 8, part 2)

Research for a Mouseion entry (brief `docs/briefs/new-entry.md`, phase 1 only), done 2026-11-26 from source and from
Code Puppy's own code run offline. Scope: what Code Puppy sends to the model endpoint in a headless single-task run as
Harbor 0.27.0 starts it (`code-puppy --yolo true --disable-ask-user-question --usage-file … --model … --prompt …`,
model type `custom_openai`, Terminal-Bench, an OpenAI-compatible Chat Completions endpoint). Nothing was committed; no
model was called; every scripted tool call was mine (file reads, `echo`, `seq`, an edit of a scratch file, an
`exit 3`), run in a scratch directory.

## Version: 0.0.971 (not on the Harness Leaderboard; latest stable on 2026-11-26)

Code Puppy releases almost daily (0.0.964–0.0.971 in November). **0.0.971** is the newest on PyPI and GitHub on
2026-11-26 (published 2026-11-21 13:47 UTC).

| What | Value |
|---|---|
| Tag | `v0.0.971` → tag object `5fc5489ca436e1d95f5166614712d79626130c8f` → commit `887194dc8809ed2ef9c90578f8b87b99dbade0f4` (2026-11-21 13:47:16 +0000, "chore: bump version [ci skip]"), tree `be51cbd52c83f1592a13a10ee44fc325c358bfea` |
| Wheel | `code_puppy-0.0.971-py3-none-any.whl`, sha256 `3d4f05debd0e28e5f2d2e548a5be417243a24d3036ab9ead2dcdd0d9f0e3b88a` (1.3 MB) |
| sdist | `code_puppy-0.0.971.tar.gz`, sha256 `4a30988c4681c71995a362c7a7d3079610bfbbf61348f8fe1217d2b70cb562c7` |
| Wheel vs tag | `code_puppy/` in the wheel equals the tag's `code_puppy/` (no differing file) |
| Plugins (separate package) | `code-puppy-core-plugins` **0.0.110** (dependency `>=0.0.110`, latest on 2026-11-26), wheel sha256 `943eeb7b5bcb70047e294158a42ccc5554977c065434167829150ecf3f9be196`, repo https://github.com/mpfaffenberger/code_puppy_core_plugins tag `v0.0.110` = `4202d48c2f484b34b59c008a6f98034e771a1c20`, MIT. **72 plugins**, all loaded by default; several change the wire (below) |
| Python | `requires-python >=3.11,<3.15`; Harbor installs with `uv tool install --python 3.13` (CPython 3.13.14 here; the patch level reaches the wire in `x-stainless-runtime-version`) |

**Dependencies are mostly unpinned** (`openai>=2.45.0`, `httpx2>=2.7`, `json-repair>=0.46.2`,
`code-puppy-core-plugins>=0.0.110`, …); only `pydantic-ai-slim[anthropic,mcp,openai]==2.64.0` and
`pydantic-ai-harness[code-mode]==0.64.0` are exact. `uv tool install --python 3.13 code-puppy==0.0.971` resolved
**123 packages** on 2026-11-26 (`uv-tool-freeze-0.0.971.txt`); two of them were published that same day (`openai`
3.60.0 at 07:10 UTC, `httpx` 0.29.0 at 15:58 UTC), and 78 differ from the repository's own `uv.lock`. Decision 11
("everything pinned, dependencies frozen") needs a constraints file (`harbor.md` §4; "For the user" 1).

Key libraries as resolved: `pydantic-ai-slim` 2.64.0 (MIT, wheel sha256 `63ccfe3f…cb1e4`), `pydantic-ai-harness`
0.64.0 (MIT, `cb4f5c59…d44f2`), `openai` 3.60.0 (Apache-2.0, `476e79f2…e496`), `httpx2` 2.16.2, `httpx` 0.29.0,
`json-repair` 0.64.9, `pydantic-core` 2.50.5, `genai-prices` 0.2.5.

## Which library sends the requests

**pydantic-ai, through the OpenAI Python SDK.** Code Puppy builds a `pydantic_ai.Agent` per run; a `custom_openai`
model becomes `pydantic_ai.models.openai.OpenAIChatModel` with an `OpenAIProvider(base_url, http_client)` whose
client is an `httpx2` async client (`create_provider_async_client`, timeout 180 s) wrapped in Code Puppy's own retry
transport (`http_retry.py`). The OpenAI SDK (`openai` 3.60.0) writes the body (compact JSON, UTF-8 not escaped) and the
`x-stainless-*` headers; pydantic-ai decides its content (messages, tools, settings). **No LiteLLM.** What this does
to the bytes:

- **pydantic-ai re-serializes every earlier tool call's arguments** (`args_as_json_str` = `pydantic_core.to_json` of
  the parsed object: compact, key order kept), and Code Puppy's tool patch first **writes the validated arguments
  back** (schema order, defaults filled, types coerced) for every call that ran. See `request-assembly.md`.
- pydantic-ai's profile logic sends reasoning back under the field it arrived in and adds an empty
  `reasoning_content` to tool-calling turns after the last user message.
- The body key order is pydantic-ai's (`model, stream, messages, max_completion_tokens, stream_options,
  tool_choice, tools`) followed by Code Puppy's `extra_body` (`thinking`, `reasoning_effort`).
- Results and retry texts are pydantic-ai's (`{"error":[…]}` validation lists, `Unknown tool name: …`), compaction
  is pydantic-ai-harness's (`SummarizingCompaction`), spilling of large results is pydantic-ai-harness's
  `ToolOutputLimits`.

So the bytes depend on three version-moving libraries (pydantic-ai, pydantic-ai-harness, openai) plus the plugin
package: all four must be frozen.

## License

MIT (`LICENSE`: "Copyright (c) 2025 Mike Pfaffenberger"). The plugin package is MIT too (GitHub licence MIT; same
author). pydantic-ai and pydantic-ai-harness are MIT (Pydantic). Quoting prompts and tool texts needs the MIT notice
kept.

## Files

| File | What |
|---|---|
| `harbor.md` | how Harbor 0.27.0 installs and starts Code Puppy (captured offline), the config it writes, what the wrapper must change |
| `prompt-assembly.md`, `system-prompt-0.0.971.txt`, `system-prompt-0.0.971-planning-agent.txt` | the 3.9 KB system prompt and how it is built; the task text rewrite (whitespace collapse, shlex quote removal); host values |
| `tools-0.0.971.json`, `tools-0.0.971-planning-agent.json` | the 17 tools as sent (main agent) and the 10 of the `planning-agent` sub-agent |
| `request-assembly.md`, `example-request-0.0.971.json` | the body (key order, `thinking`/`reasoning_effort` for GLM names, 15 % output cap), streaming, history, argument text of earlier calls, headers |
| `tool-results.md` | results as compact JSON of each tool's return model, the 10,000-character spill, shell's 256-line tail, validation and unknown-tool texts, retry budget |
| `side-calls.md` | the PyPI version check (outside the endpoint); retries (three layers); no title, summary or probe in headless mode |
| `compaction.md`, `compaction-request-0.0.971.json`, `compacted-request-0.0.971.json` | summarizing compaction at 85 % of an assumed 128k window; the summary request and the compacted context |
| `memory.md` | AGENTS.md, sessions under `~/.code_puppy/autosaves`, the kennel plugin; nothing across Harbor trials |
| `uv-tool-freeze-0.0.971.txt` | the 123 packages Harbor's install command resolved on 2026-11-26 |
| `drivers/` | the jail, the stub, the run script, the scenarios |

## Drivers (offline, the real program)

`drivers/cp_run.sh <label> <scenario.json> <port> [task]` runs the installed `code-puppy` 0.0.971 with Harbor's exact
flags and Harbor's `extra_models.json` / `puppy.cfg` (captured with `drivers/harbor_cmd.py`, base URL pointed at
`http://127.0.0.1:<port>/v1`), `HOME` and the working directory in the scratchpad, `env -i`, under
**`drivers/netjail2`**: a seccomp user-notification jail (built from round 3's `netjail.c`) that allows `connect`
only to the listed loopback port and refuses **port 53 at `connect()`**, so no socket can ever be connected to a DNS
server and DNS cannot leave by `write()`/`writev()`/`send()` either; `sendto`/`sendmsg`/`sendmmsg` with an address
are checked (every `sendmmsg` entry), DNS payloads parsed and logged; systemd-resolved, nscd and D-Bus Unix sockets
are refused; `io_uring` is disabled. `drivers/jailtest.py` and `jailtest.js` are its self-test (UDP connect+`write`,
connect+`writev`, `sendto`, `sendmsg`, unconnected `write`, `getaddrinfo`, TCP and v4-mapped TCP to outside hosts,
the resolved socket, Node's `dns.lookup`, c-ares and `fetch`: every one refused; only the listed port connected).
The model is `drivers/scripted_stub.py` (from round 6): SSE chunks with `reasoning_content` and split tool-call
deltas, answers from a JSON script. `drivers/sitelog/sitecustomize.py` (on `PYTHONPATH` for one run) logged every
host name looked up: only `pypi.org`. `drivers/cp_inspect.py` lists every plugin callback.

Scenarios: `text` (one answer), `tools` (5 requests: parallel calls, `list_files`, `read_file`, `shell`, `grep`,
`replace_in_file`, an unknown tool, unparseable arguments, a missing file, a 40,000-line output, a failing command;
also run as `toolshigh` with the effort setting of `harbor.md` §4), `shapes` (argument-text forms: reordered keys,
string numbers, `\u` escapes, missing field, non-object, non-JSON, the `{"arguments":…}` envelope, empty arguments,
an extra key), `subagent` (`invoke_agent` → `planning-agent`), `agentsmd` (git repository + `AGENTS.md`),
`multiline` (a multi-line task with quotes), `empty` (a reasoning-only reply; `<think>` tags in content), `errors`
(500, 429, 400), `compact`/`compact2` (window set to 40,000 / 12,000 tokens in `extra_models.json` and
`protected_token_count = 2000`, to reach compaction). Every run's jail log shows the same refusals and nothing else:
4 DNS `connect`s to 127.0.0.53:53 and 2 to nscd's socket (the PyPI version check), plus the allowed stub port.

## Findings in one paragraph

Code Puppy sends one **streamed** `POST /v1/chat/completions` per model call through pydantic-ai and the OpenAI SDK:
compact JSON, keys `model, stream, messages, max_completion_tokens (19200 = 15 % of the assumed 128,000-token
window), stream_options {"include_usage":true}, tool_choice "auto", tools`, then — because the model name contains
`glm-5.3` — Zhipu's `thinking {"type":"enabled","clear_thinking":false}` and `reasoning_effort` (**`"max"` with
Harbor's config; Harbor's `reasoning_effort=high` never reaches the wire**; `"high"` needs the per-model
`glm_reasoning_effort` setting). Headers: `user-agent: Code-Puppy/0.0.971`, the SDK's `x-stainless-*` set including
the Python patch version. One system message (3.9 KB): the Code Puppy persona prompt at agency "extreme", any
AGENTS.md, the skills paragraph, the execution-environment note (Linux, `/bin/sh`), a skill-namespace directory, the
headless autonomy paragraph and `Your ID is \`code-puppy-<6 random hex>\``. The task is the first user message
**after Code Puppy's attachment parser has rebuilt it**: shlex-tokenized and re-joined with single spaces, so
newlines and tabs are gone and, when shlex succeeds, quotes and backslashes are consumed. 17 tools (sub-agents,
file tools, `shell`, skills, image, `logfire_query`, `read_tool_result`), no `strict`. History: assistant
`{role, reasoning_content?, content (null if empty), tool_calls}` with **arguments rewritten**: for a call that ran,
the validated arguments in schema order with defaults filled and types coerced; for one that failed validation, the
model's JSON re-serialized compactly in its own order; unparseable text becomes `{"INVALID_JSON":"<raw>"}`; an empty
`reasoning_content` is appended (after `tool_calls`) to tool-calling turns without reasoning. Tool results are compact
JSON of each tool's return model (`{"content":…,"num_tokens":…,"error":null}`, the shell's 14-key record with its
`execution_time`), spilled past 10,000 characters to a `read_tool_result` handle with a 500 + 500 character excerpt;
shell output keeps its last 256 lines, each cut at 256 characters. At 85 % of the window it summarizes the older
history with a separate non-streamed request (own system prompt, an XML transcript, no tools, no settings) and puts
the summary in a second user message after the task. Sub-agents (`invoke_agent`) send their own requests with their
own system prompt and tools from the same process. No title, probe or summary call in headless mode; the only other
connection is a PyPI version check.

## Not verified

- No live run: KIT's streamed replies are taken from earlier recordings (`reasoning_content` deltas, `chatcmpl-tool-`
  ids).
- Whether KIT accepts `thinking {"type":"enabled","clear_thinking":false}` and `reasoning_effort: "max"` (Harbor's
  config as shipped) — if it rejected either, every request would fail with 400 and the run end at once.
- The compaction trigger's anchor on reported usage: in `compact` (window 40,000, reported `prompt_tokens` up to
  42,000) nothing compacted; in `compact2` it fired on the character estimate (`compaction.md`).
- Background sub-agents (`invoke_agent` with `background: true`), MCP servers, the Claude Code hook plugin, the
  destructive-command guards: read in the source, not run.
- Image attachments in the task (an existing `.png` path in the instruction): read in the source, not run.

## Rebuild notes (for phase 2, Fausth 0.7)

**Runner:** Python. The bytes come from pydantic-ai + the OpenAI SDK (`json.dumps(…, separators=(",", ":"),
ensure_ascii=False)`-equivalent body; `pydantic_core.to_json` for arguments and results), so a `wire.py` writes the
engine's request in pydantic-ai's key order with `extra_body` last. The cleanest stand-in for the many pydantic-ai
details (message mapping, reasoning back-fill, `INVALID_JSON`) is to run pydantic-ai's own `_map_messages` in the
runner on a history the host keeps — but that makes the rebuild a pydantic-ai client, not a Fausth harness; the
static rebuild should port the rules instead and keep pydantic-ai only for the static check.

**Argument text: none of the three forms.** Earlier calls go back as:

| Case | Text sent back | Fausth 0.7 form |
|---|---|---|
| call validated and ran | `pydantic_core.to_json(validated_args)`: schema order (top level), defaults filled, lax coercions applied (`"30"` → `30`), nested values as the model sent them | none: **new form `validated`** (or host via `pre_check` `modify` with `args_text`) |
| failed validation, JSON object | compact, model's key order, `1.0` kept | `model_order` |
| not an object / not JSON (after `json_repair`) | `{"INVALID_JSON":"<raw text>"}` | none (host) |
| repaired by `json_repair` and valid | as "validated" | none |
| `{"arguments": {…}}` envelope or junk keys on a zero-parameter tool | the unwrapped / emptied object | `pre_check` `modify` (0.7) |

**What will be hard:**

1. **The task rewrite** (`prompt-assembly.md` §3): every instruction goes through shlex tokenizing and single-space
   joining, with a fallback to whitespace splitting when quotes don't balance; existing image/video paths in the
   instruction become attachments (multi-part user content) and vanish from the text. Fausth 0.7's `user_prompt`
   `replace` can carry it, with the host computing the text (shlex semantics in Python are the easy part; images are
   a branch to stub or declare out of scope).
2. **Validated argument write-back** (above): needs the tool schemas' defaults and pydantic's lax coercion in the
   host, or a new `argument_text` form.
3. **Reasoning back-fill** (pydantic-ai `'auto'` mode): `reasoning_content: ""` added at the end of tool-calling
   assistant turns that lack it, only after the last user message, only if exactly one reasoning field name is in
   use; a reasoning-only reply is dropped from history and replaced by a mid-conversation **system** message
   `Please return text or call a tool.`
4. **Sub-agents**: `invoke_agent` runs a whole second agent (another prompt, another tool set, its own history,
   session id, depth guard) in-process; `list_agents` offers 8 (`code-puppy` itself, `agent-creator`, `helios`, `model-judge`,
   `planning-agent`, `qa-kitten`, `web-retriever`, `obsidian-agent`), plus JSON agents from `~/.code_puppy/agents`.
   One Fausth file per sub-agent (`$include`, §13.1 bindings that launch another harness).
5. **Compaction** through pydantic-ai-harness: a separate summarizer request with an XML transcript of the dropped
   messages (Python `repr` of tool returns, cut at a fixed length), an anchored "previous summary" on later rounds,
   and a context of task + summary (second user message) + protected tail.
6. **Spill** of results over 10,000 characters (head 500 + tail 500 + a handle with a per-run UUIDv7) and the
   `read_tool_result` tool that reads the spilled file.
7. **Many plugins**: 72 load; the ones that touch the wire are the prompt fragments (execution environment, skill
   namespaces), the tools they register (`browse_skill_namespace`, `logfire_query`, `save_attachments_as_references`,
   `read_tool_result`), `emoji_filter` (pre-tool), `destructive_command_guard`/`force_push_guard` (shell), `spill`.
8. **Host values**: the agent id (6 hex of a UUID4), sub-agent session ids, `execution_time` floats, spill handles,
   absolute paths in results, `AGENTS.md`, skills on disk.
9. **Retry budget**: 3 per tool name, reset by a success; the 4th consecutive failure of one tool ends the run
   (`UnexpectedModelBehavior`), as does any non-retryable HTTP error (the run then writes no usage file, and
   Harbor's guard fails the trial).

**Rows of `docs/gaps.md` it adds to:**

| Row | Code Puppy |
|---|---|
| Repair arguments before the schema check (in 0.7.0) | `json_repair` on unparseable text; `{"arguments":…}` envelope unwrapped; junk keys on zero-parameter tools dropped; the repaired text is what goes back |
| No schema check at all | (contrast) pydantic lax validation: coercion (`"30"` → `30`), `extra_forbidden`, results `{"error":[…]}` |
| A hook on the reply before its calls run (in 0.7.0) | a reasoning-only/empty reply is dropped and re-asked with a system message (`post_response` `retry`, but the nudge is a **system** message, not user) |
| Compaction shapes beyond "one user message + newest n" | task kept, summary as a second user message wrapped in `<conversation_summary>`, protected tail by tokens; summarizer request has its own system prompt and an XML transcript; later rounds pass `<previous-summary>` |
| Host values in the prompt (in 0.7.0) | agent id (`${AGENT_ID6}`), AGENTS.md, skills; the task rewrite needs `user_prompt` `replace` |
| Include another file | sub-agent files (7 other agents) |
| Call ids rewritten by the harness | ids outside `^[a-zA-Z0-9_-]+$` become `<sanitized>_<abs(hash(id)) % 10⁶>` (Python's salted `hash`, so not reproducible across processes); KIT's `chatcmpl-tool-…` ids pass unchanged |
| Calls left out of later requests | a reasoning-only reply (no text, no calls) is dropped from history |
| A decision that ends the run | retry budget exceeded (3 per tool), request limit 1000, a non-retryable HTTP error |
| Argument text as the model sent it (in 0.7.0) | **not** `as_sent`: see the new row below |
| Engine texts with JSON-escaped values | unknown tool: `{"error":"Unknown tool name: 'x'. Available tools: 'a', 'b', …"}` (sorted, `repr`-quoted); validation: `{"error":[{type,loc,msg,input}]}` |

**New rows proposed:**

| Need | Code Puppy | Stand-in | Proposal |
|---|---|---|---|
| Argument text = the validated arguments | pydantic-ai write-back: schema order, defaults filled, coercions applied, compact | host before the engine (`pre_check` `modify` with `args_text`) | `argument_text: validated` (the checked arguments, compact, in the schema's property order, defaults filled) — or keep it custom if only pydantic-ai harnesses do it |
| Unparseable arguments sent back as a wrapper object | `{"INVALID_JSON":"<raw>"}` (pydantic-ai) | host | custom (pydantic-ai rule); note Mistral Vibe's `"{}"` for the same case — two harnesses, two texts |
| The task text rewritten before it is sent | shlex re-join; attachments | host computes, `user_prompt` `replace` (0.7) | covered by 0.7; record as a harness trait |
| A nudge as a system message mid-conversation | `Please return text or call a tool.` | host | `post_response` `retry` with `role: system` for the nudge |
| Spilled results with a read-back tool | 10,000-char spill, handle, `read_tool_result` | tool pack | custom; with Vibe's large-output files, two harnesses now — a `large_output` result policy if a third appears |
| Effort set from the model's name | `glm-5.3` in the name switches on Zhipu's `thinking` and `reasoning_effort` | `wire.py` | custom (wire) |

## For the user

1. **Freezing the dependencies** (decision 11 says freeze, not to what). Options: (a) today's resolution, the set
   every capture here was made with (`uv-tool-freeze-0.0.971.txt`, 123 packages) — **recommended**; (b) the
   repository's `uv.lock` at the tag (78 packages differ, e.g. `openai` 3.39.0, `httpx2` 2.13.1, `mcp` 1.27.1);
   (c) `--exclude-newer 2026-11-21T13:48Z`, what a user got on release day. Meanwhile the run files would use (a).
2. **Effort.** Harbor's `--ak reasoning_effort=high` writes a key Code Puppy drops for this model; the wire carries
   `"max"`. By decision 11 the wrapper sets `model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high`
   (checked offline: the wire then carries `"high"`). The Zhipu `thinking` object stays (as shipped). Recommended as
   described; the only open point is whether KIT accepts the request at all (not verifiable offline).
3. **The PyPI version check** (`NO_VERSION_UPDATE=1` turns it off) is not telemetry and never reaches the model
   endpoint. Recommendation: leave it as shipped.
4. **Task rewrite.** Code Puppy flattens every multi-line Terminal-Bench instruction into one line (and strips quotes
   when they balance). That is Code Puppy as shipped through `--prompt`, so the recording keeps it; flag it in the
   entry as a behaviour the board's scores also carry.
