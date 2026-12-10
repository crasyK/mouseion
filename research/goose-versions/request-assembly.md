# Goose 1.61.1: the Chat Completions request (built-in `openai` provider, as Harbor sets it)

Sources: `crates/oi-kit-provider-types/src/formats/openai.rs` (`create_request_for_model_with_options`,
`format_messages_with_options`, `format_tools`, `extract_reasoning_effort`), `oi-kit-provider-types/src/model.rs`
(`ModelConfig`, `openai_reasoning_for_model`), `oi-kit-provider-types/src/canonical.rs` (bundled model registry),
`oi-kit-providers/src/openai.rs`, `oi-kit-providers/src/declarative.rs`. Captured in runs `g1`, `s1`, `s2`, `p3`.

## URL

`<OPENAI_HOST>/<OPENAI_BASE_PATH>`, base path default `v1/chat/completions`. Harbor sets `OPENAI_HOST` to the whole
user base URL: with `http://<proxy>/r/<trial>/v1` the request goes to **`/r/<trial>/v1/v1/chat/completions`** (run
`g1`). With `OPENAI_HOST=http://<proxy>/r/<trial>` it goes to `/r/<trial>/v1/chat/completions` (`s1`).

## Headers

```text
agent-session-id: <YYYYMMDD_N>
authorization: Bearer <key>
content-type: application/json
accept: */*
accept-encoding: zstd,gzip,deflate,br
host: …
content-length: …
```

Lowercase, no User-Agent. The `/models` probe has the same headers without `content-type`.

## Body

Keys in the order sent: `model, messages, tools, tool_choice: "auto", max_tokens, stream: true, stream_options:
{"include_usage": true}` (a `serde_json` object with insertion order kept), then any `request_params`.

- **`reasoning_effort`: not sent** for `kit.glm-5.3-flash`. `openai_reasoning_for_model` returns false when Goose's
  bundled canonical registry maps the model to a non-OpenAI record (here GLM 5.3 Flash), before it looks at a
  configured `reasoning` flag; `GOOSE_THINKING_EFFORT` is then ignored (`p2`: a declarative provider with
  `reasoning: true` still sends none). The only way found: a declarative provider's model
  `request_params: {"reasoning_effort": "high"}`, appended as the **last** key (`p3`).
- **`max_tokens`: 131072**: from the canonical record's output limit (`model_config.max_tokens`; `GOOSE_MAX_TOKENS`
  overrides). For a reasoning model the key would be `max_completion_tokens`.
- `temperature` only with `GOOSE_TEMPERATURE` (non-reasoning models). No `store`, `parallel_tool_calls`, `user`.
- Tools: `{"type":"function","function":{"name","description","parameters","strict":false}}`; `parameters` are
  schemars JSON Schemas with `$schema` (`https://json-schema.org/draft/2020-12/schema`), `title`, `format: uint32`,
  `default: null` members; **sorted by name**.

## Messages

- **System:** `{"role":"system","content":<prompt>}` (`developer` only for a recognised reasoning model).
- **User:** `{"role":"user","content":<string>}` (a plain string).
- **Assistant:** `{"role":"assistant","content":<text or null>,"tool_calls":[…],"reasoning_content":<thinking>}` —
  key order `role, content, tool_calls, reasoning_content` (reasoning **after** the calls; pi's family puts it before);
  `content: null` for a call-only turn; reasoning sent back on every assistant turn under `reasoning_content`.
- **Tool call:** `{"id":<provider id, unchanged>,"type":"function","function":{"name","arguments"}}`.
- **Tool result:** `{"role":"tool","content":<text>,"tool_call_id":<id>}`, **in the order the calls finished**
  (`s1`: `tree` before `shell`; `todo` before the long `seq`; the unparseable call last).
- **Turn context:** an extra `{"role":"user","content":"<turn-context>…</turn-context>"}` after tool results when the
  todo notes changed (`s1` request 5).

### Argument text of earlier calls

Parsed arguments re-serialised compactly in the model's key order (`{"command": "x"}` → `{"command":"x"}`): Fausth's
`model_order`. A call whose arguments don't parse is stored as **`{"name":"unparseable_tool_call","arguments":"{}"}`**
(the model's name and text are gone from history) and answered with "The tool call could not be parsed: …" (`s1`). A
wrong type stays as sent (`{"command":5}`) with an error result.

## Retries

Not provoked and not read; to be established in phase 2 (whether a retry re-sends the same body).
