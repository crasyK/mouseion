# MiniMax Code 0.7.10: request assembly

Source: the bundle's pi-ai `openai-completions` provider (`chunks/chunk-S4BFTQBS.js`: compat detection, message
conversion, stream reader), the OpenAI JS SDK 6.26.0 bundled with it, MiniMax's context manager
(`agent-modules/context-manager` in the public snapshot); bytes from the captures. Eight requests with headers in
`example-request-0.7.10.json` (host values as `${…}`).

## The probe (once per process, before the first step)

`POST {baseURL}/responses/input_tokens` (the base URL's `/chat/completions` or `/responses` suffix stripped, `/v1`
added if missing), headers `authorization: Bearer <key>`, `User-Agent: MiniMaxCode`, `X-Mavis-Session-Id`,
`X-Mavis-Agent-Id: main`, `X-Mavis-Timezone-Offset: 0`, `Content-Type: application/json`, then undici's defaults. Body:
`{"model":"kit.glm-5.3-flash","input":[{"role":"developer","content":"<system prompt>"},{"role":"user","content":
[{"type":"input_text","text":"."}]}]}`: an OpenAI Responses token count of the fixed prefix. The stub answered 404; the
run continued (token counts then come from the provider's usage and a local estimate). Sent 2 ms before the first chat
request, concurrently.

## Chat request

`POST {baseURL}/chat/completions`, compact JSON (`JSON.stringify`, non-ASCII raw). Keys in order:

| Key | Value |
|---|---|
| `model` | the custom model id |
| `messages` | below |
| `stream` | `true` |
| `stream_options` | `{"include_usage":true}` |
| `store` | `false` (pi-ai compat `supportsStore`, true for an unknown URL) |
| `max_completion_tokens` | `16384` (the custom model's default output limit; pi-ai's `maxTokensField` for an unknown URL). MiniMax lowers it near the window: `min(configured, max(floor, window − estimate − 2,048))` |
| `tools` | 20 `{type:"function", function:{name, description, parameters}}`; no `strict` |
| `reasoning_effort` | the effort: `"medium"` as Harbor configures the model (pi-ai's default level for a reasoning model), `"high"` with `thinking.defaultEffort: high` |

No `temperature`, no `tool_choice`, no `parallel_tool_calls`. The checkpoint (compaction) request has the same keys.

## Messages

- `{"role":"developer","content":"<system prompt>"}` (string).
- `{"role":"user","content":"<system-reminder>\n<deferred-tool-catalog>…"}` (string).
- `{"role":"user","content":[{"type":"text","text":"<system-reminder>\n<agent-context>…</system-reminder>\n\n<task>"}]}`
  (one text part).
- **Assistant**: `{"role":"assistant","content":<text or null>,"reasoning_content":"…","tool_calls":[…]}`; `content` is
  `null` when the reply had calls and no text; reasoning goes back under the field it arrived in (pi-ai keeps the field
  name: `reasoning_content`, `reasoning` or `reasoning_text`), on every assistant message.
- **Tool calls**: `{"id","type":"function","function":{"name","arguments"}}`, ids as received.
- **Tool**: `{"role":"tool","content":"<text>","tool_call_id":"…"}` (this key order), one per call, in call order.
- No message is merged; the system prompt, catalog and context messages stay in place on every request.

## Argument text (run `m2`)

| The model sent | Went back as |
|---|---|
| `{"limit": 5, "path": "/…/hello.txt"}` | `{"limit":5,"path":"/…/hello.txt"}` |
| `{"pattern": "*.txt"}` (unknown tool `Glob`) | `{"pattern":"*.txt"}` |
| `{"path": "/…/missing.txt"` (no closing brace) | `{"path":"/…/missing.txt"}`: completed by the stream parser, executed, and sent back repaired |

pi-ai parses streamed argument text with a partial-JSON parser and stores the object; the history writes
`JSON.stringify(object)`.

## Headers (chat request, in order)

`host`, `connection: keep-alive`, `Accept: application/json`, `X-Stainless-Retry-Count: 0`, `X-Stainless-Timeout: 1200`,
`X-Stainless-Lang: js`, `X-Stainless-Package-Version: 6.26.0`, `X-Stainless-OS: Linux`, `X-Stainless-Arch: x64`,
`X-Stainless-Runtime: node`, `X-Stainless-Runtime-Version: <node version>`, `authorization: Bearer <key>`,
`User-Agent: MiniMaxCode`, `X-Mavis-Session-Id: mvs_<32 hex>`, `X-Mavis-Agent-Id: main`, `X-Mavis-Timezone-Offset: 0`,
`content-type: application/json`, `accept-language: *`, `sec-fetch-mode: cors`, `accept-encoding: gzip, deflate`,
`content-length`. Same order on every request seen. The Node version is a host value (Harbor's nvm installs the latest
22.x); `X-Stainless-Retry-Count` counts retries.

## Effort and limits from the config

`provider add` writes the model as `{reasoning: true, thinking_config: {mode: switchable, default_value: "true"}}`
(variant `thinking`). Effort levels exist only if the entry lists `thinking.effortOptions`; `thinking.defaultEffort`
then picks one, and `mcode exec --effort <level>` can override it. `limit.context`/`limit.output` (Harbor's
`context_window`/`max_output_tokens` options, or `provider add --context-limit/--output-limit`) replace the defaults
200,000 / 16,384.
