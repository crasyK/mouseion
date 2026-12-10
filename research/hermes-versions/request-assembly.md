# Hermes Agent 0.22.6: the main-loop request

Scope: Harbor's Hermes adapter with `--api-format openai_chat_completions` (`harbor.md` §2), i.e. provider `custom`,
`api_mode: chat_completions`, an OpenAI-compatible endpoint at an unknown (local or Tailscale) host. Source: tag
`v0.22.6`; line numbers are the tag's.

**How this was checked.** The body was produced by the tag's own code path without starting an agent: the
`ChatCompletionsTransport.build_kwargs` with the `custom` provider profile, the same stream flags and SDK-transform
bypass the streaming caller adds, then `openai==2.54.0` writing into an in-process `httpx.MockTransport`
(`scratchpad/hermes-r/scripts-main/wire_build.py`, `example_0226.py`). The message shapes were then checked against
the board's 0.22.1 trial: rebuilding its four main requests from the exported session (`hermes-session.jsonl`) with
the same rules reproduces the **request-to-request byte growth exactly** (13,560, 1,329 and 1,852 bytes, equal to the
meter's `req_bytes` differences). The absolute sizes are off by a constant that sits in the tool schemas (§4), so the
history rules are verified and the 0.22.1 tool list is not.

## 1. Route and transport

| | Value | Source |
|---|---|---|
| Endpoint | `POST <base_url>/chat/completions` | OpenAI SDK |
| Client | `openai==2.54.0` (pinned, `pyproject.toml:40`), `httpx==0.28.1` | |
| Streaming | always for the main loop (`_should_stream`, `agent/turn_api_call.py:46-68`: profile `custom` sets no `supports_streaming`) | |
| Provider profile | `plugins/model-providers/custom/__init__.py` (`CustomProfile`), looked up for `custom:runtime` via the `custom:` fallback (`providers/__init__.py:241-248`) | |
| Body builder | `_build_chat_completions_kwargs` (`agent/chat_completion_helpers.py:1437-1484`) → `ChatCompletionsTransport.build_kwargs` → `_build_kwargs_from_profile` (`agent/transports/chat_completions.py:565-701`) | |
| Stream call | `_open_chat_stream` (`chat_completion_helpers.py:2943-2955`): `{**api_kwargs, "stream": True, "timeout": httpx.Timeout(...)}`, adds `stream_options: {"include_usage": true}`, then `bypass_chat_sdk_request_transform` | |

## 2. Body: keys, order, serialisation (verified)

First request, keys in wire order:

```
messages, model, reasoning_effort, stream, stream_options, tools
```

- The order is the OpenAI SDK's parameter order for `chat.completions.create` (its body dict literal); absent
  parameters are dropped. `messages` and `tools` are moved into `extra_body` by
  `bypass_sdk_request_transform(..., keep_slots=True)` (`agent/sdk_transform_bypass.py:40-63`) with empty
  placeholders left in their typed slots, so the SDK's merge keeps their position: the bytes are the same as without
  the bypass (#93650).
- Serialisation by httpx 0.28: **compact** (`,` and `:` with no spaces), **`ensure_ascii=False`** (UTF-8; the prompt's
  `—`, `→`, `信息图` go out raw), keys in insertion order.
- Never sent on this route: `temperature` (profile has no fixed temperature, caller passes none), `top_p`,
  `tool_choice`, `parallel_tool_calls`, `store`, `max_tokens`/`max_completion_tokens` (§6), `prompt_cache_key`
  (`supports_prompt_cache_key` false for `custom`, `transports/chat_completions.py:411-418`), `extra_body` keys,
  `user`, `metadata`. No `cache_control` markers: prompt caching is enabled only for Claude/Qwen-family routes
  (`anthropic_prompt_cache_policy`, `agent/agent_runtime_helpers.py:1739-1800`).
- `stream_options` is dropped for the rest of the session if the endpoint once rejects it with 400/422 naming
  `stream_options` (`chat_completion_helpers.py:2420-2430, 3586-3593`).

`example-request-0.22.6.json` holds the first request for Terminal-Bench `regex-log` (47,179 bytes with the
placeholder system prompt) and the shapes of the second request's new messages.

## 3. Messages

Built by `build_api_messages` (`agent/turn_context.py:1316-1429`) and `assemble_api_request`
(`agent/turn_request_assembly.py:106-286`), then `ChatCompletionsTransport.convert_messages` /
`_sanitize_message` (`transports/chat_completions.py:454-562`).

**Every string `content` is `.strip()`ed** on the wire copy (system, user, assistant and tool alike,
`turn_request_assembly.py:190-194`), and tool-call arguments are canonicalised (below). Stored history is untouched.

| Role | Wire shape (key order) | Notes |
|---|---|---|
| system | `{"role": "system", "content": <cached prompt>}` | built once per session (`system-prompt-0.22.6.txt`), plus `"\n\n" + ephemeral_system_prompt` if one is configured (none under Harbor); first message |
| user | `{"role": "user", "content": <text>}` | the task text, stripped. A per-turn injection (memory prefetch, plugin context, gateway notes) would be appended as `"\n\n" + …` and stored in the `api_content` sidecar so later requests replay it (`turn_context.py:124-135, 913-939`); none applies under Harbor (see the onboarding caveat below) |
| assistant | `{"role": "assistant", "content": <text or "">, "reasoning": <text>, "reasoning_content": <text>, "tool_calls": [...]}` | from `build_assistant_message` (`chat_completion_helpers.py:1638-1700`): stored keys `role, content, reasoning, finish_reason, timestamp, reasoning_content, reasoning_details, tool_calls`; the wire copy drops `finish_reason`, `timestamp`, `reasoning_details` and underscore keys |
| tool | `{"role": "tool", "content": <result>, "tool_call_id": <id>}` | stored as `role, name, tool_name, content, tool_call_id, timestamp` (`agent/tool_dispatch_helpers.py:455-480`); the transport strips `name` on tool messages (`transports/chat_completions.py:490-491`), `tool_name` via `_STRIP_MSG_KEYS` (`:39-46`) and `timestamp` via `PERSISTENCE_ONLY_MESSAGE_FIELDS` (`agent/message_metadata.py:46-55`, popped in `turn_context.py:1361-1362`) |

**Reasoning sent back.** For provider `custom` the route reads the carriers `{reasoning_content, reasoning}`
(`_REASONING_CARRIER_ROUTES`, `agent/message_sanitization.py:645-681`; local hosts get the same set,
`:718-734`), so **every earlier assistant turn carries its reasoning text twice**, under `reasoning` and
`reasoning_content`, in that order (the keys keep their stored positions; `apply_reasoning_content_policy`,
`:856-890`). A turn without reasoning carries neither key. `reasoning_details` is stripped. Verified by the
byte growth of the board's requests 2-4.

**Tool calls.** `{"id": <server's id>, "type": "function", "function": {"name": <name>, "arguments": <canonical
JSON>}}`: `call_id`/`response_item_id` are stripped (`_STRIP_TC_KEYS`). The id is the provider's own
(`_assistant_tool_call_dict`, `chat_completion_helpers.py:1589-1612`); only if the provider sent none does Hermes mint
one (`_deterministic_call_id`). **Arguments are re-serialised** as
`json.dumps(json.loads(arguments), separators=(",", ":"), sort_keys=True)` (`_canonicalize_tool_call_arguments`,
`agent/conversation_loop.py:1071-1089`): compact, **keys sorted**, `ensure_ascii=True` (non-ASCII as `\uXXXX`). If
the stored arguments don't parse, `_repair_tool_call_arguments` is used (`:1103-1123`). The board's record shows
`{"content":"…","path":"/app/regex.txt"}` for a `write_file` call: sorted.

**Dropped or rewritten on the wire copy only:** thinking-only assistant turns (no text, no tool calls) are dropped and
adjacent user messages merged (`drop_thinking_only_and_merge_users`, `agent/agent_runtime_helpers.py:1206-1240`); an
empty non-final user/assistant message gets an interrupted placeholder (`fill_empty_non_final_wire_payload`,
`:2652-2660`; an assistant message with tool calls is not empty, so its `"content": ""` stays, as verified); lone
surrogates are removed (`_sanitize_messages_surrogates`); orphaned tool results are repaired
(`_sanitize_api_messages`).

**Onboarding caveat.** On the first message of a fresh install the gateway may stage a note
(`first_contact_turn_note`, `agent/onboarding.py:146-175`, `tui_gateway/prompt_turn.py:629-659`):
`"[System note: This is the user's very first message ever. If this message is itself a real request or task, DO THE
TASK FIRST … briefly introduce yourself and mention that /help shows available commands, in one or two sentences.]"`
or a longer profile-build directive, appended to the user message. The board's 0.22.1 trial ran the same code on a
fresh container and its user row has `api_content: None`, i.e. no note was sent; the gate (`session_count_ge(2)`, an
existing `onboarding.seen` flag, …) that suppressed it was not identified. Expect it absent; check recording run 1.

## 4. Tools

`tools-0.22.6.json`: 19 entries, `[{"type": "function", "function": {"name", "description", "parameters"}}]`, sent
unchanged (`convert_tools` is the identity). Order: the 16 surviving tools **sorted by name** (`registry.get_definitions`
iterates `sorted(tool_names)`, `tools/registry.py:878-906`), then the tool-search bridge `tool_search`,
`tool_describe`, `tool_call` appended by `assemble_tool_defs` because six tools are deferred by default
(`browser_vault`, `cronjob_manage`, `desktop_project`, `session_search`, `process_manage`, `todo_list`; their one-line
catalog sits in `tool_search`'s description). How the list was rendered and which entries depend on the environment
is in `prompt-assembly.md` §5. The `terminal`/`patch`/`read_file` schemas do not change per request; tools are frozen
for the session and re-derived only at compaction (`#97073`).

The 0.22.1 tool list rendered the same way (`tools-0.22.1.json`) makes the board's four requests 94 bytes too large
with `cronjob_manage` listed and 25 bytes too small without it, a constant offset in every request: one tool
description in the board's container differed from the render by a few dozen bytes. Not resolved; candidates are the
environment-dependent descriptions (`browser_exec` header, `vision_analyze`, `text_to_speech`, `delegate_task`).

## 5. Reasoning effort

- Top-level `reasoning_effort`, from the `custom` profile (`build_api_kwargs_extras`,
  `plugins/model-providers/custom/__init__.py:56-84`): the configured effort clamped to the OpenAI-compatible set
  (`none, minimal, low, medium, high, xhigh, max`; `ultra` → `max`); `"none"` when thinking is off (plus
  `extra_body.think: false` only for Ollama hosts); `"default"` for `api.groq.com`.
- **Unset effort → `"medium"`** (`default_reasoning_config`, `:46-54`, via `unset_reasoning_default`,
  `agent/reasoning_params.py:50-85`), unless the model catalog marks the model as non-reasoning. Harbor passes no
  `--reasoning`, so a plain Harbor run sends `"reasoning_effort":"medium"`; `--reasoning high` (or
  `agent.reasoning_effort: high`) sends `"high"`. Same rule in 0.22.1.
- If the endpoint rejects the level, the field is omitted for the rest of the session
  (`_reasoning_effort_rejected`, `chat_completion_helpers.py:1302-1310`).
- What comes back: streamed `delta.reasoning_content` / `delta.reasoning` / `reasoning_details` are collected
  (`StreamCarriers`) and stored as above.

## 6. `max_tokens`

Not sent by default: `agent.max_tokens` is unset (no `model.max_tokens` in Harbor's config) and the custom profile
declares no `get_max_tokens` (`_apply_max_tokens`, `transports/chat_completions.py:376-385`). It appears only on
recovery paths, as `max_tokens` (the `max_tokens_param_fn` of a chat route):

- a tool call cut off mid-arguments: up to four re-sends with `boosted_output_cap` = `base·2ⁿ` (base 4096 when nothing
  was set), at most `max(32768, 2×cap)` and the model's known output limit (`agent/turn_truncation.py:388-424`);
- context overflow and credit recovery (`turn_overflow.py:290`, `turn_recovery.py:614`).

## 7. Retries, re-sends and nudges

- **Turn-level retries**: `agent.api_max_retries`, default 3 (`agent/agent_init.py:1340-1345`). Waits:
  `Retry-After` if the error carries one, else `jittered_backoff(n, base_delay=2, max_delay=60)` for API errors
  (`agent/turn_recovery.py:1473`), base 5 s for invalid responses (`turn_response_check.py:335`), base 5 s / max 60 s
  for empty responses (`turn_empty_response.py:70`). `jittered_backoff` = `min(base·2ⁿ⁻¹, max) + U(0, 0.5·delay)`
  (`agent/retry_utils.py:121-134`). The SDK's own retries are off: request clients are built with `max_retries=0`
  (`agent/client_lifecycle.py:450`, auxiliary clients `auxiliary_client.py:195-204`).
- **Stream re-sends**: a dropped or stale stream is re-sent with backoff `1, 2, 4 s` (no jitter,
  `chat_completion_helpers.py:3509`); the stale-stream watchdog's timeouts depend on the route (local endpoints get
  longer ones). The board measured first retries after 0.2, 2.6, 5.1 s and stalled calls re-sent after ~905 s
  (`research/board-trajectories/wire/README.md`).
- **Length cut-offs**: a text reply cut at `length` gets up to three continuation turns, each a new user message
  `"[System: Your previous response was truncated by the output length limit. Continue exactly where you left off. Do
  not restart or repeat prior text. Finish the answer directly.]"`; a broken stream gets
  `"[System: The previous response was cut off by a network error mid-stream — a transport interruption, NOT a change in
  your capabilities. …]"` or, when a tool call was lost, the "Your previous tool call (…) was too large …" variant
  (`agent/conversation_loop.py:989-1019`, `agent/turn_truncation.py:330-352`). These rows carry
  `_length_continuation_nudge` (stripped on the wire).
- Other in-loop texts (tool loop warnings, unknown-tool and bad-argument results) are in `tool-results.md`; the
  default-off gates (`verify_on_stop: false`, `intent_ack_continuation: auto` = Responses only) add nothing on this
  route (`hermes_cli/config_defaults.py:150-210`).

## 8. Headers (partly verified)

SDK defaults as captured: `accept: application/json`, `content-type: application/json`,
`user-agent: OpenAI/Python 2.54.0`, `x-stainless-lang: python`, `x-stainless-package-version: 2.54.0`,
`x-stainless-os: Linux`, `x-stainless-arch: x64`, `x-stainless-runtime: CPython`,
`x-stainless-runtime-version: <container Python, 3.14.x>`, `x-stainless-async: false`,
`x-stainless-retry-count: 0`, `x-stainless-read-timeout: <read timeout>`, `authorization: Bearer <key>`,
`accept-encoding: gzip, deflate`. No Hermes-specific headers for an unknown host (`_ROUTE_DEFAULT_HEADERS`,
`agent/client_lifecycle.py:38-51`, and the `custom` profile has none). Not verified: the exact read-timeout value
Hermes passes per request, and whether Hermes's keep-alive client (`process_bootstrap.build_keepalive_http_client`)
adds or reorders headers.

## 9. 0.22.1 → 0.22.6

Unchanged for this route: body keys and order, reasoning replay (both carriers), argument canonicalisation, tool
message shape, the unset-effort default, no `max_tokens`. What changes the bytes between the two versions is the
content: the system prompt (`system-prompt.diff`), the tool list (`clarify` removed in one-shot runs,
`skill_manage` kept; descriptions of `browser_exec`, `delegate_task`, `search_files`, `skill_view`, `terminal`,
`web_extract`, `web_search`, `tool_search` changed; `tools.diff`), and the OpenAI SDK version in the headers (0.22.1
pins `openai==2.24.0`).

## 10. Not verified

- A live request from Hermes itself: everything above is the tag's code driven offline.
- The few-dozen-byte tool-description difference against the board (§4), and therefore which environment-dependent
  descriptions a Harbor container produces.
- The onboarding-note gate (§3).
- Headers beyond the SDK defaults (§8).
- The `openai-api`/Responses route (Harbor without `--api-format`): not documented here beyond `harbor.md`.
