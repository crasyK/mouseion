# Codex 0.162.1: request assembly (Responses API) and what a translator must answer

Source paths relative to `codex-rs/`. This file is meant to be enough to write (a) the recording proxy's
Responses ↔ Chat Completions translation (plan §3 step 7) and (b) the Responses writer of a Rust runner on Fausth's
`engines/rs`. Examples: `example-request-0.162.1.json`.

## 1. Endpoint and transport

- `POST {base_url}/responses`, where `base_url` is the provider's (`openai_base_url` for the built-in provider,
  `model_providers.<id>.base_url` otherwise); query parameters only if the provider config sets `query_params`.
- Body: `serde_json::to_vec(&ResponsesApiRequest)` (`codex-api/src/endpoint/responses.rs` `stream_request` →
  `http-client` `EncodedJsonBody::encode`): compact JSON, UTF-8, struct field order, no ASCII escaping. zstd request
  compression only with a ChatGPT login on the built-in provider (`responses_request_compression`): never here.
- Streaming always (`stream: true`); `Accept: text/event-stream`.
- **The built-in `openai` provider first tries the Responses WebSocket** (`supports_websockets: true`,
  `ws://…/responses`, header `OpenAI-Beta`-style `responses_websockets=2026-02-06`), with a startup "prewarm"
  (`response.create` with `generate: false`) and up to 5 stream retries before it falls back to HTTP for the rest of
  the session ("Falling back from WebSockets to HTTPS transport"). A custom provider has `supports_websockets: false`
  unless its config says otherwise: HTTP only. (`core/src/client.rs`, `core/src/session/startup_prewarm.rs`,
  `core/src/responses_retry.rs`)

## 2. Body keys, in order

From `ResponsesApiRequest` (`codex-api/src/common.rs`; "Keep routing fields first"):

| Key | Value in a Harbor run | Notes |
|---|---|---|
| `model` | `"kit.glm-5.3-flash"` | the slug Harbor passes with `--model` (provider prefix removed) |
| `stream` | `true` | |
| `service_tier` | absent | only when a tier is configured and the model advertises it |
| `input` | the item list (§3) | |
| `tools` | the tool list (`tools-0.162.1*.json`) | `[]` in the compaction request; absent only with Responses Lite |
| `tool_choice` | `"auto"` | always |
| `parallel_tool_calls` | `true` | `false` in the compaction request (empty `Prompt`) |
| `reasoning` | `{"effort":"high","summary":"auto"}` | `effort` from `-c model_reasoning_effort=<v>` (else the model's default, none for the fallback → key omitted); `summary` from `model_reasoning_summary`, default `auto` (the fallback sets `supports_reasoning_summary_parameter: true`); `context` only with Responses Lite |
| `store` | `false` | always |
| `stream_options` | absent | only for the built-in provider with concurrent reasoning summaries enabled |
| `include` | `["reasoning.encrypted_content"]` | always |
| `prompt_cache_key` | the thread id (UUIDv7) | same on every request of the run |
| `text` | absent | `verbosity` only for models that support it; a JSON schema only with `--output-schema` |
| `client_metadata` | object of strings (§5) | a `HashMap`: **key order differs per request** |
| `access_programs` | absent | ChatGPT-only |

No `instructions`, `max_output_tokens`, `temperature`, `top_p`, `previous_response_id` or `metadata`. Codex sends no
reply limit at all; KIT's default applies unless the proxy adds one.

## 3. Input items

Serialization of `ResponseItem` (`protocol/src/models.rs`, field order as written; `None` options omitted):

| Item | JSON keys in order |
|---|---|
| message | `type:"message"`, `id`?, `role` (`developer`/`user`/`assistant`), `content` [parts], `phase`? (`commentary`/`final_answer`, assistant only), `internal_chat_message_metadata_passthrough`? (built-in provider only) |
| content part | `{"type":"input_text","text":…}` for developer/user, `{"type":"output_text","text":…}` for assistant (images: `input_image`) |
| reasoning | `type:"reasoning"`, `id`?, `summary` [`{"type":"summary_text","text"}`], `content`? [`{"type":"reasoning_text","text"}`] (**sent only when it holds `reasoning_text`**), `encrypted_content` (always present, `null` allowed) |
| function_call | `type:"function_call"`, `id`?, `name`, `namespace`? (for `multi_agent_v1` tools), `arguments` (**the model's string, unchanged**), `call_id` |
| function_call_output | `type:"function_call_output"`, `id` (`fco_<UUIDv7>`, Codex's own; corrected 2026-11-26), `call_id`, `output` (a plain string, or an array of content items for images) |
| custom_tool_call(_output), web_search_call, … | not produced with this tool set |

**Ids.** Codex keeps the ids of output items and re-sends them, except ids without a `prefix_` part
(`prepare_response_items_for_request`: `ResponseItemId::is_prefixed` = contains `_` with non-empty sides), which are
removed before sending. Its own items get `msg_<UUIDv7>`; the base prompt `msg_<UUIDv5(thread,text)>`. **A translator
must give every output item a prefixed id (`rs_…`, `msg_…`, `fc_…`) or none; Codex sends back whatever it got.**

**The first request** is items 0–3 of `prompt-assembly.md` §3. **Later requests** append, in stream order, every
item the previous response delivered in `response.output_item.done`, then the `function_call_output` of each call in
call order, then the next request goes out (same thread, same `prompt_cache_key`). A new user turn (not in a
one-shot `codex exec`) appends a user message. Checked with a resumed rollout
(`example-request-0.162.1.json`, `custom_provider_second_turn_after_one_tool_round`): reasoning items keep `summary`,
raw `content` and `encrypted_content` as received; assistant messages keep `phase`; `function_call.arguments` keeps
the model's spacing and key order.

**Reasoning round trip.** If the translator turns Chat Completions' `reasoning_content` into a `reasoning` item with
`content: [{"type":"reasoning_text","text":…}]`, Codex sends that text back on every later request (the board saw
reasoning kept in context for Codex as for every harness, `board-trajectories/context/reasoning_kept.csv`). The
translator then decides how a `reasoning` input item becomes Chat Completions again (e.g. `reasoning_content` on the
next assistant message) — a choice that changes what KIT sees, not what Codex sends.

## 4. Turn logic around the requests (source)

- A response whose output holds `function_call`s → run them (tools that declare parallel support may run at once,
  `core/src/tools/parallel.rs`), append their outputs in call order, request again.
- A response with no calls ends the turn; `codex exec` then exits (last agent message printed). No extra request.
- `end_turn` in `response.completed` is read but not needed.
- Hooks, goals: with an active goal the goal runtime may start a continuation turn (`ext/goal/src/runtime.rs`), not
  exercised.

## 5. `client_metadata` and headers

`client_metadata` (custom provider; the built-in provider adds `mcp_attribution: "{\"status\":\"none\"}"`):
`session_id`, `thread_id`, `turn_id`, `root_turn_id`, `x-codex-window-id` (`<thread>:<window number>`, +1 after each
compaction), `x-codex-installation-id` (UUID persisted in `$CODEX_HOME/installation_id`), `x-codex-turn-metadata` (a
JSON string with keys in fixed order: `installation_id, session_id, thread_id, agent_name:"/root", turn_id,
window_id, window_number, context_window_id, request_kind:"turn", root_turn_id, thread_source:"user",
turn_trigger:"exec", sandbox:"none", sandbox_mode:"danger-full-access", auto_review_enabled:false,
node_repl_auto_review_required:false, node_repl_disabled:false, turn_started_at_unix_ms, analytics_enabled:true,
model, reasoning_effort`). Every value is a string.

Headers (source: `build_responses_options`, `requests/headers.rs`, `responses_metadata.rs`): `Authorization: Bearer
<key>`, `Content-Type: application/json`, `Accept: text/event-stream`, `session-id`, `thread-id`,
`x-client-request-id` (thread id), `originator` (exec: `codex_exec`), `x-codex-window-id`, `x-codex-turn-metadata`
(ASCII JSON), `User-Agent` (`codex_exec/0.162.1 (…)`, host-dependent), the built-in provider's `version: 0.162.1`
and `OpenAI-Organization`/`OpenAI-Project` from env if set; `x-codex-inference-call-id` **only when
`CODEX_ROLLOUT_TRACE_ROOT` is set**.

## 6. Reasoning effort

`-c model_reasoning_effort=<v>` (Harbor's `reasoning_effort` option) accepts `none|minimal|low|medium|high|xhigh|max`;
the fallback metadata lists no supported levels, and the value goes out unchanged as `reasoning.effort` (captured:
`high`). The board's bridge accepted only `low|medium|high` and mapped the rest (`BRIDGE_EFFORT_FOR`). How the
translator maps `reasoning.effort` to KIT's `reasoning_effort` is the proxy's decision; for byte identity of Codex's
request it doesn't matter.

## 7. The SSE stream Codex parses (`codex-api/src/sse/responses.rs`)

Codex reads `data:` lines as JSON events with a `type`. It acts on:

| Event | Fields read | Effect |
|---|---|---|
| `response.created` | `response.id` | start |
| `response.output_item.added` | `item` (a `ResponseItem`) | UI only |
| `response.output_text.delta` | `delta` | UI streaming only |
| `response.reasoning_summary_text.delta` / `.done`, `response.reasoning_summary_part.added` | `delta`, `summary_index`, `item_id`, `text` | UI only |
| `response.reasoning_text.delta` | `delta`, `content_index` | UI only |
| **`response.output_item.done`** | **`item`** | **the only way an item enters history**; an item that fails to deserialize is dropped silently |
| **`response.completed`** | `response.id` (required string), `response.usage` (`input_tokens`, `input_tokens_details.cached_tokens`, `output_tokens`, `output_tokens_details.reasoning_tokens`, `total_tokens`), `end_turn`? | ends the response; usage drives compaction (§ `compaction.md`) |
| `response.incomplete` | `response.incomplete_details.reason` | `interrupted` = end; `content_filter` → error; anything else (e.g. `max_output_tokens`) → stream error, retried |
| `response.failed` | `response.error.code`, `message` | `context_length_exceeded` → compaction path; `insufficient_quota`, `usage_not_included`, `invalid_prompt`, `cyber_policy` → fatal; `server_is_overloaded`, `rate_limit_exceeded`/`slow_down` → retry with server delay |
| `error` | `error` | only a "flex unavailable" shape is mapped |

Ignored: `response.in_progress`, `response.content_part.added/done`, `response.function_call_arguments.delta/done`,
`response.output_text.done`, `response.reasoning_summary_part.done`, `response.metadata`, any other `*.delta`.
Unparseable `data:` is skipped. **The stream must end with `response.completed`** (or `incomplete`/`failed`):
"stream closed before response.completed" is an error and the whole request is retried. Idle timeout between
events: 300 s (`stream_idle_timeout_ms`). Response headers read: `openai-model`/`x-openai-model`, rate-limit
headers, `X-Models-Etag`, `x-request-id`, `x-codex-turn-state` (sticky routing; echoed on later requests of the
turn).

**Minimum a translator must emit per model call**, in order: `response.created` (with `response.id`); for each
output item `response.output_item.done` with a complete item:

```json
{"type":"reasoning","id":"rs_…","summary":[],"content":[{"type":"reasoning_text","text":"<reasoning_content>"}],"encrypted_content":null}
{"type":"message","id":"msg_…","role":"assistant","content":[{"type":"output_text","text":"<content>"}]}
{"type":"function_call","id":"fc_…","name":"<name>","arguments":"<arguments string as streamed>","call_id":"<tool_call id>"}
```

then `response.completed` with `id` and `usage`. Deltas are optional (UI only). The item order is the translator's;
Codex re-sends it as given, so reasoning-before-text-before-calls (the order of a Chat Completions reply) is the
natural choice. HF's `responses.js` (the board's bridge, pinned build `7011f496679d`) is an existing implementation of
this mapping.

**HTTP errors** (non-200 before the stream): 5xx and transport errors are retried by the transport
(`retry_5xx`, `retry_transport`; `retry_429: false`); 401 runs auth recovery; other 4xx are fatal for the turn, **a 400 with
`error.code = "context_length_exceeded"` included** (corrected 2026-11-26: only a streamed `response.failed` with that
code is a context-window error, and it fails a turn too; README.md, Corrections).

## 8. Retries (measured on the board: 0.5 s, 0.9 s; ≤ 6 attempts)

- **Transport level** (`codex-client/src/retry.rs`): `request_max_retries` = 4 (5 attempts), backoff
  `200 ms × 2^(n−1)` with ±10% jitter: 0.2, 0.4, 0.8, 1.6 s. The body is re-serialized for each attempt from the
  same struct (same bytes).
- **Stream level** (`core/src/responses_retry.rs`): `stream_max_retries` = 5; each retry **rebuilds the request**
  (new `client_metadata` map, so its key order may change; the rest is identical) after a backoff, emitting
  "Reconnecting... n/5".
- **Connection failures** retry without limit, 5 s doubling to 60 s ("Reconnecting... waiting for network";
  feature `unbounded_connection_retries`, on by default). A proxy outage therefore stalls Codex until Harbor's
  timeout instead of failing the trial.
