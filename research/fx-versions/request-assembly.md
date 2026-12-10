# fx 0.0.16: request assembly

Source: tag `v0.0.16`; the request writer is `src/gateway/chat_completions_protocol.zig` (`build_request`,
`write_request`, `write_replay`), with `gateway/tool_call_ids.zig`, `core/tooling/model_tool_schema.zig`,
`core/config/configured_provider.zig`, `core/config/model_capabilities.zig`. Checked by running the released binary
offline: first request and, by resuming the board session, all eight of the board trial's request sizes (README).

## 1. Route

A configured provider (`~/.fx/settings.json` → `providers.<id>`, protocol `openai-chat-completions`) selected by
`FX_PROVIDER=<id>`, model `FX_MODEL`. `POST <base_url>/chat/completions` with fx's own HTTP client (Zig `std.http`),
HTTP/1.1, `connection: close`, streamed. Nothing else is requested (no probe, no model list, no title).

Headers, in order [binary]: `host`, `authorization: Bearer <key from the named env>`, `user-agent: fx/0.0.16`,
`connection: close`, `content-length`, `content-type: application/json`, `accept: text/event-stream`. No session or
request ids.

`base_url` rules (`validate_url`): `https`, or `http` only to `127.0.0.1`, `[::1]`, `localhost`; no user info, query,
fragment; strict host and port syntax. Otherwise `InsecureBaseUrl`/`InvalidBaseUrl` at start.

## 2. Body: keys and order

```json
{"model":"kit.glm-5.3-flash","stream":true,"stream_options":{"include_usage":true},"messages":[…],"tools":[…]}
```

Written literally in this order, then optionally (`write_request`):

| Key | When |
|---|---|
| `tool_choice` | only if the provider sets `tool_choice_mode: "send"` (default `omit`) and tools are present; value `"auto"`/`"required"`/`"none"` |
| `parallel_tool_calls` | only if provider options set it (not on this route) |
| `max_tokens` | only when the model's `max_output_tokens` is known (`model_metadata` in the provider definition): `requestOutputTokens` = that limit, or `min(cap, window / divisor)` when it is not below the window; or on the empty-length retry (§5) |

**There is no `reasoning_effort` key in the writer.** Neither `settings.effort` nor `fx ask --effort` reaches a
configured Chat Completions provider (offline: `effort: high` → none sent; board: none in 8 of 8).
`temperature`, `top_p`, `user`, `prompt_cache_key`: never.

## 3. Messages

Two lanes, written in order: `instructions` (the seven system messages, `prompt-assembly.md`) then the conversation.
Each message is written as:

```text
{"role":<role>,"content":<string|null|parts>[,<replay fields>][,"tool_call_id":<id>][,"tool_calls":[…]]}
```

| Piece | Rule |
|---|---|
| `role` | `system`, `user`, `assistant`, `tool` |
| `content` | the text as a JSON string; **`null`** for an assistant reply without text (board: 4 of 7 replies); user messages with images become a parts array (`text`, `image_url` with a data URL) |
| replay fields | the reply's stored provider fields, re-emitted under their own names in arrival order: any of `reasoning`, `reasoning_content`, `reasoning_details` (values re-serialised from parsed JSON; numbers keep their original text). Only if the stored `provider_replay.source` (provider binding + model) equals the current one and its `_tool_call_ids` equal the message's call ids; else all dropped. The private `_tool_call_ids` list never goes on the wire. A reply without reasoning has none |
| `tool_call_id` | tool messages, after the (absent) replay fields |
| `tool_calls` | `{"id":…,"type":"function","function":{"name":…,"arguments":<text>}}` per call, in reply order |

- **Arguments:** the streamed text, unchanged (KIT's spaced form stays spaced). Unparseable text is stored as
  `argument_integrity: malformed_json` and persisted, then resent, as `{}` (`core/session/session_json.zig`); the
  call's result is the "not valid JSON" failure (`tool-results.md`).
- **Ids:** kept if every id is portable (`[A-Za-z0-9_-]`, 1–64 bytes); otherwise each non-portable id becomes
  `fx_<first 20 bytes of sha256(id) in lowercase hex>_<n>` in calls and results alike (`tool_call_ids.zig`).
- **Tool images** from a run of tool messages are sent after that run as one extra `user` message
  (`write_tool_image_follow_up`).
- Empty assistant messages (no text, no calls, no replay) are skipped.
- **History is append-only.** Changes of cwd, date, permission mode or folder rules do not rewrite the system messages;
  fx appends an `<fx-context-update>` block to the end of the next user message or tool result (README, rebuild note 5).

## 4. Tools

`{"type":"function","function":{"name":…,"description":…,"parameters":…}}`, 14 tools in fx's order
(`tools-0.0.16.json`): `read_file, glob_files, grep_files, edit_file, write_file, shell, subagent, capability_search,
skill, install_skill, mcp_select_tool, ask_user_question, web_fetch, read_tool_result`. Descriptions are capped at
1,024 bytes (cut to 1,009 bytes + `... [truncated]`; none of the 14 reaches it: the longest, `shell`, is 982).
Built-in schemas are written by `model_tool_schema.writeObjectSchema` with fixed key orders per construct, e.g.
`{"type":"object","properties":{…},"additionalProperties":false,"required":[…]}`, string fields
`{"type":"string","minLength":1,"description":…}`, integer fields `{"type":"integer","minimum":0,"maximum":…,
"description":…}`, arrays `{"type":"array","minItems":…,"maxItems":…,"items":…}`; the dump is authoritative. Dynamic
(MCP) schemas are re-serialised from parsed JSON. `web_search` is not a function tool on this route; its guidance is a
system message.

## 5. Streaming, stops, retries

- SSE reducer (`Reducer.accept`): text from `delta.content`; reasoning from `delta.reasoning`,
  `delta.reasoning_content` and `delta.reasoning_details` (each kept as received); tool calls by `index`; the reply's
  `model` is checked (identity). Unadvertised tool names and invalid arguments are returned as sent and handled by
  the tool layer.
- `finish_reason: content_filter` is an error; a reply cut at `length` before any text is re-sent with a larger
  `max_tokens` when the window is known ("The reply ran out of output tokens before any text. Retrying with a higher
  limit."; `orchestrator.zig`).
- Retries (`model_response_recovery.zig`): `Retry-After` honoured up to 30 s; throttled (429) retries wait at least
  60 s; billable retries within a 15-minute window. Board: about 0.3, 1, 2 s between attempts, up to 7 attempts; a
  stalled call was abandoned after ~700 s (2 cases).

## 6. The exact bytes (for the Python wire module)

fx writes the envelope by hand and every string value with Zig's `std.json.Stringify.value(…, .{})`. Measured on
the 0.0.16 binary with a task holding all 31 C0 controls, DEL, `/`, `"`, `\`, `é`, `漢`, `😀`, U+2028, U+2029,
U+0085 and U+FEFF:

| Input | Written as |
|---|---|
| `"` `\` | `\"` `\\` |
| U+0008, U+0009, U+000A, U+000C, U+000D | `\b` `\t` `\n` `\f` `\r` |
| other U+0001–U+001F | `\u00XX`, **lowercase** hex (`\u001b`, `\u000b`) |
| U+007F (DEL), `/`, `<>&'` | raw |
| all non-ASCII (é, CJK, emoji, U+2028, U+2029, U+0085, BOM) | raw UTF-8, no `\u` escapes |
| integers (`max_tokens`, schema bounds) | decimal, no sign for positives, no exponent |
| `null` / `true` / `false` | literal |
| separators | none: `,` and `:` without spaces, no trailing newline |

This is exactly Python's `json.dumps(value, ensure_ascii=False, separators=(",", ":"))` for strings that are valid
Unicode: Python also writes `\b \t \n \f \r`, lowercase `\u00XX` for other controls, and DEL and `/` raw. Checked
end to end: the 43,993-byte resumed request, parsed with `json.loads` and dumped that way, equals fx's bytes. So the
wire module needs only:

1. **dicts built in fx's key order** (§2, §3, §4; `tools-0.0.16.json` as dumped);
2. **numbers inside replayed provider fields kept as their original text** (fx parses them with
   `parse_numbers = false`; Python must load those with `parse_float`/`parse_int` that keep the source text, or
   splice the raw JSON) — KIT's `reasoning_content` is a string, so this matters only for `reasoning_details`;
3. **no float anywhere else** (fx writes none on this route);
4. invalid UTF-8: fx sanitises tool output and file text into readable escapes before it reaches a message (0.0.16
   release notes); not exercised here — a lone surrogate would differ between Zig and Python.

Bodies are not compressed.
