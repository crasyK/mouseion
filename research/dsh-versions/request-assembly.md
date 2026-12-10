# dsh 0.2.2-rc.1: request assembly

Source: `@deepseek-ai/dsh-llm-pi-ai` (`adapter.ts` `streamWithSnapshot`, `context.ts` `toPiContext`, `replay.ts`
`toPiAssistant`, `catalog.ts` `resolveRouteModels`), `@deepseek-ai/dsh-llm` (`attributionHeaders`, retry policy),
`@deepseek-ai/dsh-agent-loop`; below them **pi-ai's `openai-completions` module** (`buildParams`, `convertMessages`,
`convertTools`, `getCompat`) and `simple-options` (`buildBaseOptions`, `clampMaxTokensToContext`), read at pi-ai
1.5.0, 1.5.2 and 1.6.1. Checked by running dsh offline: the board trial's six main requests and its title call rebuild
to the meter's byte counts exactly (README §Verification). `example-request-0.2.2-rc.1.json` shows the Mouseion setup.

## 1. Route

The profile patch (`harbor.md`) declares a route of `@deepseek-ai/dsh-llm-pi-ai` with `api: openai-completions`,
`baseURL`, `apiKeyEnv`, a model list and the route's default `reasoning`. dsh builds a static pi-ai provider for it and
calls pi-ai's `streamSimple(model, context, options)` once per step:

```ts
{ apiKey, reasoning: <effort>, maxTokens?: <configured max>, sessionId: <session id>, headers: <attribution>,
  signal, maxRetries: 0 /* dsh retries itself */, temperature?: never set by the agent }
```

`POST <baseURL>/chat/completions`, streamed, through pi-ai's OpenAI SDK client and the global `fetch`. Nothing is
requested before it: no model list, no probe, no token count.

## 2. Body: keys and order

```json
{"model":"kit.glm-5.3-flash","messages":[…],"stream":true,"stream_options":{"include_usage":true},"store":false,"max_completion_tokens":128000,"tools":[…],"reasoning_effort":"high"}
```

pi-ai's `buildParams` (identical in 1.5.0/1.5.2/1.6.1 for this route):

| Key | Rule |
|---|---|
| `model` | the route model id |
| `messages` | §4 |
| `stream` | `true` |
| `prompt_cache_key`, `prompt_cache_retention` | not sent (only for `api.openai.com` or long retention) |
| `stream_options` | `{"include_usage":true}` |
| `store` | `false` (pi-ai's `supportsStore` detection for a custom host) |
| `max_completion_tokens` | §3 (always present) |
| `temperature` | never (the agent sets none) |
| `tools` | §5; absent only if no tools |
| `tool_choice` | never |
| `reasoning_effort` | `thinkingLevelMap[effort]` (dsh writes the map from `reasoningEfforts`; identity in our patch): `"high"` for the main thread, `"low"` for the title call |

No `top_p`, `parallel_tool_calls`, `seed`, `user`, `metadata`, `strict`, `chat_template_kwargs`.

## 3. `max_completion_tokens`

pi-ai `buildBaseOptions`: `clampMaxTokensToContext(model, context, options.maxTokens ?? model.maxTokens)`:

- `options.maxTokens` is the route model's **configured** `maxTokens` (the board: 131,072); with none configured dsh
  passes none and pi-ai uses `model.maxTokens`, which dsh defaults to **128,000** for an uncatalogued model
  (`DEFAULT_MAX_TOKENS`). The title call passes 4,096 (`maxOutputTokens`), the compaction summary 65,536.
- The clamp (pi-ai ≥1.5.1): `margin = max(4096, ceil(0.15·input))`, `room = window − input − margin`; if
  `room < 32768` then `room = min(32768, window − input − 4096)`; result `min(max, max(1, room))`. pi-ai 1.5.0 used
  `min(max, max(1, window − input − 4096))`.
- **`input` is a character estimate of the whole context**: pi-ai uses the last assistant message's usage when it has
  one, but dsh rebuilds every replayed assistant message with zero usage (`emptyPiUsage()` in `replay.ts`), so the
  estimate is `ceil(chars/3.5)` of the system prompt, every message, and the tools' JSON. `window` is the configured
  `contextWindow` or dsh's default **1,000,000**.

So with dsh's defaults every main request sends 128,000 until the estimate passes ~750,000 tokens; with the board's
window of 1,048,576 it sent 131,072 throughout. On small windows the clamp drops to tiny values (the board saw limits
of 1 on Flint and Ripple: `../board-trajectories/wire/README.md`).

## 4. Messages

dsh's session history is projected to a pi-ai `Context` (`toPiContext`), then pi-ai's `convertMessages` writes the wire:

| Message | Wire shape |
|---|---|
| system | `{"role":"system","content":"<prompt>"}`: the request's system text plus any leading system messages joined with `"\n\n"`. `developer` instead if `supportsDeveloperRole` resolves true (pi-ai 1.5.x default for a custom host with a reasoning model); the patch sets it false |
| user (task, reminders, runtime context, compaction checkpoint) | `{"role":"user","content":"<text>"}`: dsh joins a message's text blocks with `""` (no separator) into one string. Images: content array with a handle text part and an `image_url` part (vision models only) |
| later system text (mid-run) | as a user message `<system-reminder>\n<text>\n</system-reminder>` (with `</system-reminder>` escaped) because the route has no `supportsMidConvoSystemMessages` |
| assistant | `{"role":"assistant","content":<text or null>,"<reasoning field>":<thinking>,"tool_calls":[…],"reasoning_details":[…]}` (§4.1) |
| tool result | `{"role":"tool","content":"<text>","tool_call_id":"<id>"}`: dsh's rendered result as one string; an empty result becomes `(no output)`; `isError` is not on the wire |

### 4.1 Assistant turns

From dsh's durable content (text, reasoning, tool-call blocks; arguments stored as the model's raw string) plus the
adapter's replay state (pi-ai thinking signatures, response id, stop reason):

- `content`: the non-blank text blocks joined with `""` as a string, else `null`.
- **Reasoning is sent back** for replies from the same route and model: if the stream carried `reasoning_details`
  (the HF router did), they go back as `reasoning_details` (the parsed array); otherwise the thinking text, joined with
  `"\n"`, under the field it arrived in (`reasoning_content` on KIT, `reasoning` or `reasoning_text` elsewhere). A reply
  whose replay state is missing or from another adapter degrades to "foreign" history and its reasoning is dropped by
  pi-ai's cross-model rule.
- `tool_calls[].function.arguments` = `JSON.stringify(JSON.parse(raw))`: key order kept, whitespace removed (pi's
  `model_order`). Unparseable or non-object arguments become `{}` and go back as `"{}"`.
- Ids pass through unchanged (KIT's `call_…` ids; no rewrite for a custom route).
- Key order: `role, content, <reasoning field>, tool_calls` (or `role, content, tool_calls, reasoning_details`).
- An assistant message with neither content nor calls is skipped.

### 4.2 Order of a step's messages

`system`, the task, [AGENTS.md reminder], runtime context, then per step: assistant, one `tool` message per call in
call order, then any injected context (repeat reminders, job notices) as user messages. History is append-only except
for compaction (`compaction.md`).

## 5. Tools

`{"type":"function","function":{"name","description","parameters"}}` per tool, in the order of §5 of
`prompt-assembly.md`; parameters as each plugin declares them (JSON Schema, `additionalProperties: false` on most); no
`strict` key (pi-ai `supportsStrictMode` false for a custom host). 23 tools, 19,533 bytes compact
(`tools-0.2.2-rc.1.json`).

## 6. Headers

`Authorization: Bearer <key from apiKeyEnv>`, `Content-Type: application/json`, `Accept: application/json`, the OpenAI
SDK's `X-Stainless-*` set (`X-Stainless-Package-Version` = the OpenAI SDK pi-ai resolved: 7.59.0 with pi-ai 1.6.1,
7.19.0 with 1.5.x; `X-Stainless-Runtime-Version` = Node's), and **`User-Agent: deepseek-harness/0.2.2-rc.1
(+https://github.com/deepseek-ai/deepseek-harness)`** (dsh's `attributionHeaders()`, set after any profile headers, so it
replaces pi's `pi/<version> (…)`). No session or affinity headers.

## 7. Retries and errors

- pi-ai's own retries are off (`maxRetries: 0`). dsh's `llm-retry` retries a step with the same request on
  `EMPTY_RESPONSE`, `RATE_LIMIT` (429), `SERVER` (5xx), `TIMEOUT`, `TRANSPORT` (dropped stream): up to 5 retries,
  500 ms doubling to 10 s, ±10 % jitter, honouring a provider delay up to 10 s.
- Not retried: 400 / 413 (`INVALID_REQUEST`), 401/403, quota, 404 and anything else (`PI_AI_ERROR`): the turn ends with
  an error, except a context overflow (pi-ai's overflow detection → `CONTEXT_WINDOW_EXCEEDED`), which compacts and
  re-sends (`compaction.md`).
- A reply cut at `length` ends the turn; its calls are not run and nothing is re-sent.
- The stream idle watchdog (`streamIdleTimeoutMs`) aborts a silent stream.

## 8. Streaming parser

pi-ai's (`openai-completions` `stream`): content deltas, reasoning from `reasoning_content` / `reasoning` /
`reasoning_text` (first field seen names the block) or `reasoning_details`, tool-call deltas accumulated by index
(arguments as raw text; dsh parses them once at the end), usage from the final chunk, `finish_reason` mapped to
stop / length / toolUse. dsh assembles blocks (`BlockAssembler`) and stores the raw argument strings.
