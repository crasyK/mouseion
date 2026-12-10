# Codex 0.162.1: the model-facing layer

Phase 1 of Mouseion's Codex entry (round 2, `docs/plan-automation.md` §5; brief `docs/briefs/new-entry.md`). Done
2026-11-26 from source and from the shipped binary's own request builder, offline. Scope: what Codex sends to the
model endpoint (and anywhere else) in a headless single-task run as Harbor 0.27.0 starts it
(`codex exec … --json -- <task>`), Terminal-Bench, an OpenAI-compatible endpoint. TUI, app server UI, cloud tasks,
realtime voice and the integrations are out of scope except where they change those bytes. Nothing was committed;
no model was called; no Codex request left the machine (every non-Unix socket was refused, below).

## Sources

**Canonical repo:** https://github.com/openai/codex (Rust workspace `codex-rs/`; the npm package `@openai/codex` is a
Node launcher for a per-platform static binary).

| Item | Identity |
|---|---|
| Git tag | `rust-v0.162.1`, tag object `7a078f6bb4ce0dc2a81408b334ce52979d92c603`, commit `092d3acd6bec3e3a14bdc7e7a2810ab628ab759d` (2026-10-09) |
| npm `@openai/codex@0.162.1` | tarball sha256 `0b4b2e33a65883e4f69c903484d8dd7770b3cb8b324f520068b6fd85d42b65ea` (npm shasum `7ff2553e…d487`, published 2026-10-09T19:50:30Z) |
| npm `@openai/codex@0.162.1-linux-x64` (the binary Harbor's `npm install -g` pulls on x86-64 Linux) | tarball sha256 `7417711678b464eee70664126e39e88bb3c84c2928da0e71f14b56e04ff5c09f`; binary `vendor/x86_64-unknown-linux-musl/bin/codex` (static musl, sha256 `628e35487d888a28f0427fc37501da529dd3d81fcbad7a2c3421c1e8670d92e1`, prints `codex-cli 0.162.1`) |
| Harbor | `harbor==0.27.0` wheel (sha256 `79c4eea0…3a00`, Apache-2.0), adapter `harbor/agents/installed/codex.py` |
| The board's Codex | 0.162.1 through its own `HFCodex` subclass and a pinned `huggingface/responses.js` bridge (`hlb/harbor_ext/agents.py`, `hlb/wiring.py` `_codex`, `docs/decisions.md` of the Space, read 2026-11-26) |

Downloads (untrusted, read only) are in the session scratchpad
(`/tmp/claude-1000/-home-mark-research/87b146b9-a738-4c73-beed-733ee9eeea5a/scratchpad/dl/`): a shallow clone of the
tag and the two npm tarballs. Source paths below are relative to `codex-rs/`.

## License

Apache-2.0 (repo `LICENSE`, `codex-cli/package.json` `"license": "Apache-2.0"`), with a `NOTICE` file. Copying or
quoting the prompts, tool texts or logic requires keeping the licence and the notice. The repo's `NOTICE` (6 lines)
reads in full:

```text
OpenAI Codex
Copyright 2025 OpenAI

This project includes code derived from [Ratatui](https://github.com/ratatui/ratatui), licensed under the MIT license.
Copyright (c) 2016-2022 Florian Dehau
Copyright (c) 2023-2025 The Ratatui Developers
```

The Ratatui part concerns the TUI, not anything a rebuild copies. The bundled system
skills under `$CODEX_HOME/skills/.system/` and the voice runtime libraries in the npm package carry their own
licences (LGPL-2.1 among them, `codex-resources/voice/licenses/`); none of them reach the model's bytes except the
skills' names, descriptions and paths.

## How the request bytes were produced (driver)

Codex has two offline doors to its own builders:

- `codex debug prompt-input [PROMPT]` renders the model-visible `input` list without entering the turn loop
  (`core/src/prompt_debug.rs`); it lacks the tools and request fields.
- **`CODEX_ROLLOUT_TRACE_ROOT=<dir>`** makes Codex write every request it is about to send, the exact
  `ResponsesApiRequest` struct, to `<dir>/trace-*/payloads/<n>.json` before the HTTP call
  (`rollout-trace/src/inference.rs` `record_started`, called from `core/src/client.rs` `stream_responses_api`).
  The HTTP body is `serde_json::to_vec` of the same struct (`http-client/src/request.rs` `EncodedJsonBody::encode`),
  so the wire bytes are the payload's compact form (key order kept; serde writes UTF-8 without ASCII escaping, the
  same escapes as Python's `json.dumps(ensure_ascii=False, separators=(",", ":"))` for these texts).

The capture ran the shipped binary with `codex exec` exactly as Harbor builds the command, under a seccomp launcher
that refuses every socket except `AF_UNIX` (`EACCES`), so DNS, TCP, UDP and netlink all fail and nothing leaves the
machine; `unshare -rn` is not permitted on this host. Codex builds the request, traces it, fails to connect, and
retries forever ("Reconnecting... waiting for network", feature `unbounded_connection_retries`); `timeout 25` ends it.
No model reply ever arrives, so no tool runs; only Codex's own startup work ran (a shell snapshot of `bash`, a
failing `git ls-remote` of the plugins repo). Scripts (copied to `drivers/`, with the three `config-*.toml`; paths
inside point at the session scratchpad):

| Script | What |
|---|---|
| `nonet.c` | seccomp-bpf launcher: `socket()` for any family but `AF_UNIX` → `EACCES`, `io_uring_setup` → `ENOSYS`, then `execvp` |
| `codex-capture.sh <run> <config.toml> <codex exec flags>` | fresh `HOME`, `CODEX_HOME` (the given `config.toml`, an `auth.json` with a placeholder key), cwd `<run>/app`, `env -i`, stdin `/dev/null`; extracts the first traced request |
| `codex-render.py` | turns the captures into this folder's files, host values as `${…}` |

Runs: `codex-run1` (Harbor's config as written for `-m openai/kit.glm-5.3-flash --base-url …`: built-in `openai`
provider + `openai_base_url`), `codex-run2` (a custom provider with `wire_api = "responses"`), `codex-run3` (custom
provider, `web_search = "disabled"`, `features.multi_agent = false`: the board's settings without its catalog), and
a `codex exec resume --last` of `codex-run2` after appending one crafted tool round to its rollout file (how history
items go back). All with `--dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model kit.glm-5.3-flash
--json --enable unified_exec -c model_reasoning_effort=high` and the Terminal-Bench `regex-log` task text.

## Files

| File | What | Built from |
|---|---|---|
| `harbor.md` | how Harbor 0.27.0 installs, configures and runs Codex; the three configurations and what each changes on the wire; what a Mouseion wrapper and the proxy must do | `harbor/agents/installed/codex.py`; `model-provider-info/src/lib.rs`, `model-provider/src/capabilities.rs`, `core/src/client.rs` |
| `system-prompt-0.162.1.txt` | the base instructions as sent (first `developer` message; no host values) | `models-manager/prompt.md` minus the plan sections (`prompts/src/update_plan_instructions.rs`) |
| `first-messages-0.162.1.txt` | the other three leading items: a `developer` message (skills, permissions), a `user` message (`<environment_context>`), the task | captures |
| `prompt-assembly.md` | the fallback model metadata, the item order, every host value, what varies with config | `core/src/session/*`, `core/src/context/*`, `prompts/`, `models-manager/src/model_info.rs` |
| `tools-0.162.1.json` | the `tools` array as Harbor's default config sends it (9 entries: 8 functions incl. a `namespace` of 5, and the hosted `web_search`) | capture `codex-run1` |
| `tools-0.162.1-websearch-off-multiagent-off.json` | the board's tool set (7 functions) | capture `codex-run3` |
| `request-assembly.md` | the Responses body key by key, input item shapes, how history and reasoning go back, ids, headers, retries, the **SSE events Codex parses** and the minimum the proxy must emit | `core/src/client.rs`, `codex-api/src/{endpoint,sse,requests}/`, `protocol/src/models.rs` |
| `example-request-0.162.1.json` | first requests for the three configurations and the second turn's input after a tool round, placeholders for host values | captures |
| `tool-results.md` | `exec_command`/`write_stdin` result text, truncation, error texts | `core/src/tools/context.rs`, `core/src/unified_exec/*`, `utils/output-truncation`, `utils/string/src/truncate.rs`, `core/src/tools/{registry,router}.rs`, `core/src/tools/handlers/*` |
| `side-calls.md` | WebSocket attempts, plugin sync, telemetry, model list, retries: when, where to | trace log of the captures; `core/src/session/startup_prewarm.rs`, `core-plugins`, `model-provider/src/models_endpoint.rs`, `core/src/responses_retry.rs` |
| `compaction.md` | trigger, the local summary request, the history afterwards; the remote (v2) path of the built-in provider | `core/src/compact.rs`, `prompts/templates/compact/*`, `protocol/src/openai_models.rs` |
| `memory.md` | memories (off), goals (on), skills, AGENTS.md, what persists in `$CODEX_HOME` | `features/src/lib.rs`, `ext/goal`, `core/src/agents_md*.rs` |

## What Codex sends, in one paragraph

One `POST <base>/responses` per model call, streamed (`stream: true`, `Accept: text/event-stream`), body keys in this
order: `model`, `stream`, `input`, `tools`, `tool_choice: "auto"`, `parallel_tool_calls: true`,
`reasoning: {effort, summary: "auto"}`, `store: false`, `include: ["reasoning.encrypted_content"]`,
`prompt_cache_key` (= thread id), `client_metadata` (ids and a JSON-in-a-string turn metadata; a Rust `HashMap`, so
**its key order changes from request to request**). No `instructions` field: the 16,979-character base prompt is the
first `input` item, a `developer` message with a deterministic id `msg_<UUIDv5(thread, text)>`. Then a `developer`
message (skills list with `$CODEX_HOME` paths; permissions text), a `user` message with `<environment_context>` (cwd,
shell, date, timezone, filesystem), and the task; every item carries an id `msg_<UUIDv7>`. History goes back as
Responses items: `reasoning` (summary, raw `reasoning_text`, `encrypted_content`), assistant `message` (with `phase`),
`function_call` (the model's `arguments` string unchanged, its `call_id`), `function_call_output` (plain string).
Tools: `exec_command`, `write_stdin`, `request_user_input`, `view_image`, a `namespace` `multi_agent_v1` (5 functions),
`get_goal`, `create_goal`, `update_goal`, and the hosted `web_search` tool, with Harbor's defaults. First request
40.6–41.3 KB (30.6 KB without web search and multi-agent); the board measured 6.5k tokens.

## What the board's numbers say, explained

- **"Codex reasons least" (40% of output tokens) and "never sends parallel calls".** Not a request setting: Codex
  sends `parallel_tool_calls: true` and `reasoning.effort` as given; the board's bridge turned the Responses request
  into Chat Completions, so what the model saw was the bridge's translation. The base prompt asks for preambles
  before tool calls and terse final answers (`system-prompt-0.162.1.txt`), and the fallback metadata drops the
  planning sections; both plausibly shape the split, unmeasured here.
- **4 tool names, 85% shell.** With `web_search` and `multi_agent` off (the board) the model sees 7 functions; two
  of them (`request_user_input`, which answers "unavailable in Default mode", and the goals) are rarely useful in
  a one-shot task.
- **~10 KB tool output with a header.** `exec_command` results start with `Chunk ID`, `Wall time`, `Process exited
  with code`, `Original token count`, `Output:`; output is cut in the middle at the fallback's 10,000-byte policy
  (`tool-results.md`).
- **Compaction at 244k, the hardest cut (to ~8k).** Unknown model → fallback metadata: window 272,000, effective
  95%, auto-compaction at 90% = 244,800 tokens; the history after compaction keeps only the initial context, at most
  20,000 tokens of the user's own messages and the summary (`compaction.md`).
- **No side calls to the model endpoint.** Confirmed from source for a custom provider (no title, no model list
  with a base URL and an API key). With Harbor's built-in `openai` provider Codex first tries the Responses
  WebSocket (`side-calls.md`); the board's bridge was a custom provider, so it never saw that.
- **Retries: 0.5 s, 0.9 s; at most 6 attempts.** Transport retries `request_max_retries = 4` (5 attempts, base
  200 ms backoff) inside each of `stream_max_retries = 5` stream attempts; connection failures retry without end
  (`request-assembly.md` §8).

## Corrections (2026-11-26, from the rebuild's static check)

The rebuild (`harnesses/codex/0.162.1/`) ran the shipped binary against a scripted model through a test instance of
the recording proxy (18 scenarios, `checks/static_check.sh`) and read the source where it depends on it. Where that
differs from the files here:

- **`function_call_output` items carry an id**, `fco_<UUIDv7>`, assigned when Codex records the output; the
  second-turn example (`example-request-0.162.1.json`) came from a resumed rollout, whose outputs had none.
- **A failed stream keeps what arrived.** Codex records every `output_item.done` item (and starts its calls) as it
  arrives; after `response.incomplete` (KIT's `length`), `response.failed` or a cut, the retried request is rebuilt
  from that history, so it carries the items and the calls' outputs. Six failed attempts in a row end the turn
  (`codex exec` exits 1); HTTP 5xx are first retried by the transport with the same bytes.
- **An HTTP 400 with `context_length_exceeded` is a failed turn**, not a context-window error: Codex reads that code
  only from a streamed `response.failed`, and even then a turn fails rather than compacts (only the summary request
  drops its oldest item). A summary request is retried on any error, up to six attempts.
- **Compaction:** the prompt goes as a user message without an id; the summary request's `x-codex-turn-metadata` has
  `"request_kind":"compaction"` and a `compaction` object instead of `model`/`reasoning_effort`; afterwards the window
  number advances, the initial context gets new ids, the task keeps its id, and the summary falls back to an earlier
  assistant message when the summary reply has none.
- **In `x-codex-turn-metadata`** `window_number` and `turn_started_at_unix_ms` are numbers and the flags booleans
  (`client_metadata`'s own values are all strings).
- **Telemetry:** `[analytics] enabled = false` alone turns the OTLP metrics exporter off (`core/src/otel_init.rs`); the
  requests then differ only in `"analytics_enabled":false` inside `client_metadata`.
- **`system-prompt-0.162.1.txt`** ends with one newline more than the text Codex sends (which ends with `\n\n`); the
  exact text is `harnesses/codex/0.162.1/checks/renders/base-instructions.txt`.
- **Tool outputs come back in call order**, an unknown tool's and a parse error's included (checked with a reply
  mixing them).

## Not verified

- No live Codex run: all bytes come from the shipped binary building its first request offline, plus one resumed
  request from a crafted rollout. Recording run 1 is the real check.
- The exact SSE sequence a Responses translator must emit was read from the parser, not exercised; the minimal set
  in `request-assembly.md` §7 is the parser's, not a tested proxy's.
- Whether the curated-plugins sync (which succeeds in a container with internet) changes any prompt or tool for an
  API-key login (source says no: apps and tool suggestions need a ChatGPT login, and the fallback metadata turns
  plugin and app instructions off).
- The WebSocket handshake behaviour against an HTTP proxy that refuses the upgrade (only "connection refused" was
  observed offline).
- Goal continuation turns in `codex exec` (code present in `ext/goal/src/runtime.rs`; not exercised).
- Request headers beyond the source reading (`User-Agent` text, `originator` value in exec mode).

## Rebuild notes (for phase 2)

**What will be hard.**

1. **The Responses wire in the runner.** Fausth's engines render Chat Completions (§9); the Rust runner needs its
   own Responses writer: item list with ids, `developer` role, reasoning items, `phase`, `client_metadata`. Pure host
   wire, but large. Byte identity needs the key order of each item type (`protocol/src/models.rs` field order) and
   `client_metadata`'s order, which is a per-request `HashMap` iteration order: **not reproducible**; the replay has
   to compare `client_metadata` as a set, or take its order from the recording (a host value).
2. **Host values everywhere.** Item ids are UUIDv7 (time + random) per message; the base-instructions id is UUIDv5 of
   the thread id; `turn_id`, `context_window_id`, `installation_id`, `turn_started_at_unix_ms`; with the built-in
   provider also `create_time` floats; tool results carry a random 6-hex `Chunk ID` and a 4-decimal wall time. All
   must come from the recording.
3. **What the proxy hands back becomes part of the next request.** Reasoning item ids, `summary`,
   `encrypted_content`, `phase`, message ids and the order of output items are the translator's choices, and Codex
   re-sends them verbatim (ids without a `prefix_` are dropped). The translation must be deterministic and recorded
   (the proxy records Codex's request before translating and the translated answer as received: plan §3 step 7).
4. **Which configuration is "the original".** Harbor's default (built-in `openai` provider) makes WebSocket attempts
   and would compact through OpenAI's server (`compaction_trigger` items), which KIT can't serve; the board used a
   custom provider. The entry has to pin one (see `harbor.md`, "For the user").
5. **Compaction** is an in-thread request with no tools whose replacement history re-emits the initial context and
   keeps up to 20k tokens of user messages before a prefixed summary.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | Codex |
|---|---|
| Host values in the prompt | `<environment_context>` (cwd, shell, date, timezone, workspace root), skills root `$CODEX_HOME/skills/.system`, plus per-item ids and `client_metadata` values (C2) |
| Argument text as the model sent it | Codex keeps `arguments` as the raw string from the stream and sends it back unchanged (`FunctionCall.arguments: String`); a third harness for `as_sent` (C4) |
| Engine texts with JSON-escaped values; the host's text for any engine failure | unknown tool `unsupported call: <name>`; bad arguments `failed to parse function arguments: <serde_json error>` (Rust serde wording: a Rust runner gets it for free) (C5) |
| No schema check at all | Codex never validates against the JSON Schema it sends; arguments are deserialized into each handler's struct, and serde's errors are the only check (C5) |
| Compaction shapes beyond "one user message + newest n" | replacement = initial context + last user messages (≤ 20,000 tokens, newest kept, oldest cut in the middle) + summary user message; the initial context is inserted before the last real user message (C6) |
| System prompt and tools in the `pre_request` input | the summary request is the main request's history + the prompt, with `tools: []` (C6) |
| Check after the last reply | nothing (no title, no summary); none needed |

**New rows to propose (not added to `docs/gaps.md`):**

| # | Need | Codex | Stand-in | Proposal |
|---|---|---|---|---|
| C1 | **Leading context messages**: several fixed messages between the system prompt and the task, with their own roles and no wrapper | `developer` (skills + permissions, two content parts) and `user` (`<environment_context>`) before the task, re-emitted after compaction | host wire inserts them | `session_start` `add_context` with `as: message`, `role`, `wrap: false` (rendered as separate messages, not appended to `system`); check Qwen Code's first user message and Kimi Code's first messages, which look alike |
| C2 | Per-message ids and request metadata the harness invents | `msg_<UUIDv7>` per item, UUIDv5 for the base prompt, `client_metadata` with a random key order | host wire from the recording | none (host values); the replay compares `client_metadata` as an unordered object |
| C3 | **Responses-style replies**: a reply is an ordered list of items (several reasoning items, commentary messages, calls) with ids and a `phase` | `reasoning`/`message`/`function_call` items in stream order, each re-sent with its id | the host keeps the item list next to the log entry (`reasoning_opaque` can't hold order) | an optional `items` (provider-neutral ordered parts) on assistant log entries, or keep it host-side as custom |
| C4 | Argument text unchanged | see above | host | joins the `as_sent` row |
| C5 | Argument check by the handler's type | serde | host `reasons` | joins "No schema check" |
| C6 | Summary request without tools; history rebuilt with re-emitted context | `compact.rs` | host | joins the compaction rows |
| C7 | **Tools the provider runs, and tool groups** | hosted `web_search` (no function, answered by the provider) and the `namespace` `multi_agent_v1` grouping 5 functions | the board turned both off | per-tool `hosted: true` (rendered, never executed) and a `namespace` grouping in the declaration, only if a configuration keeps them |
| C8 | Sub-agents | `multi_agent_v1` spawns threads (off on the board) | — | `core_spawn` (§10) if the entry keeps multi-agent |
