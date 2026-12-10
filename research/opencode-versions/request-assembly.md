# OpenCode 2.2.7: the request body

Captured from OpenCode's own request path (`README.md`) and read in `ai/src/protocols/openai-chat.ts` (the Chat
protocol of `@opencode/ai/providers/openai-compatible`), `core/src/session/model-request.ts`,
`core/src/session/runner/to-llm-message.ts`. Paths under `packages/`. Example: `example-request-2.2.7.json`.

## Transport

`POST <baseURL>/chat/completions`, `content-type: application/json`, `Authorization: Bearer <key>` (`{env:…}` from the
config), compact UTF-8 JSON (`Route.make` encodes the body with its Schema; key order is the object's, see below).
Headers set by OpenCode (`core/src/session/model-request.ts:313-328`): `user-agent: opencode/latest/2.2.7/opencode`,
`x-opencode-client`, `x-opencode-project` (project hash), `x-opencode-session`, `x-opencode-session-id`,
`x-session-affinity`, `x-session-id` (the session id), plus tracing `b3` and `traceparent`. Not compared by the replay.

## Keys and their order

`fromRequest` (`openai-chat.ts`) builds an object literal; `undefined` members vanish in JSON:

```
model, messages, tools, tool_choice, stream, stream_options, tool_stream, max_completion_tokens | max_tokens,
temperature, top_p, frequency_penalty, presence_penalty, seed, stop, store, prompt_cache_key, …, reasoning_effort,
verbosity, service_tier, parallel_tool_calls, metadata, safety_identifier
```

Under Harbor (provider id `openai`, a GLM model, effort `high`) a main request is exactly
`{"model", "messages", "tools", "stream": true, "stream_options": {"include_usage": true}, "store": false,
"reasoning_effort": "high"}`.

| Key | Value under Harbor | Why |
|---|---|---|
| `tools` | 13 entries `{type: "function", function: {name, description, parameters, strict: false}}` | `lowerTool`; `strict: false` because the provider supports strict mode (`detectSupportsStrictMode`); `[]` when no tools but tool history; absent with neither |
| `tool_choice` | absent | set only on the step-limit step (no limit here) |
| `max_completion_tokens` | **absent** | the OpenAI plugin deletes `maxTokens` for provider id `openai` (`core/src/plugin/provider/openai.ts:322-329`); with another provider id it is `outputLimit` (32,000 for an unknown model with no `limit`; driver scenario with provider `kit`) |
| `store` | `false` | `detectSupportsStore`: provider id `openai` |
| `reasoning_effort` | `high` | the session variant `#high` (Harbor `--ak reasoning_effort=high`) |
| `prompt_cache_key` | absent | only with `capabilities.promptCacheKey` |
| `tool_stream` | absent | Z.ai hosts only |

## Messages

`toLLMMessages` (`to-llm-message.ts`) then `lowerMessages` (`openai-chat.ts`):

| Message | Wire form |
|---|---|
| system | `{role: "system", content: <parts joined by "\n">}` (`prompt-assembly.md`) |
| user | `{role: "user", content: <text>}`: a plain string when all parts are text without cache markers; never merged with a neighbouring user message (synthetic messages and a compaction nudge give two in a row) |
| assistant | `{role, content, tool_calls?, reasoning_details?, reasoning_opaque?, <reasoning field>?}` in that key order |
| tool | `{role: "tool", tool_call_id, content}`, one per call, in call order, right after its assistant message; attachments (images, PDFs) follow as one user message |

**Assistant messages.** From the stored reply: empty text parts and empty reasoning are dropped; reasoning is dropped
when the reply ended in an error or its reasoning was interrupted (`to-llm-message.ts:178-200`). `content` is `null`
when there is no text and at least one call, else the text (whitespace kept, `"   "` with a call stays `"   "`). A
message whose parts are all whitespace-only text is left out (`lowerMessages`). Reasoning goes back on **every**
earlier assistant message (no turn rule) under the field it streamed in (`reasoning_content` from KIT, `reasoning` if
the server used that; `reasoningField` in the part's provider metadata), as one string (the reply's reasoning
deltas concatenated).

**Tool calls.** `{id, type: "function", function: {name, arguments}}`; `extra_content` only for Gemini signatures.
- `id`: the provider's id, cut to 40 characters for provider id `openai` (`toolCallID`; KIT's 30-character
  `chatcmpl-tool-…` ids are unchanged); the same cut on `tool_call_id`.
- `name`: as the model wrote it (a `bash` call stays `bash` though `shell` ran).
- `arguments` (**the argument text**): `ProviderShared.encodeJson(part.input)`, i.e. `JSON.stringify` of the value
  `JSON.parse` made of the model's text (`ai/src/utils/json.ts`, Schema `fromJsonString`): compact, the model's key
  order (array-index keys first, as JavaScript objects order them), raw non-ASCII, ECMAScript numbers (`2.0e1` → `20`,
  `1e1` → `10`). This is Fausth's **`model_order`** (§9.4) exactly. Special cases (`core/src/session/runner/
  publish-llm-event.ts`): empty text → `{}` (`raw || "{}"`); text that isn't JSON → `{}` and the call fails with the
  input-JSON envelope; JSON that isn't an object → stored and sent back as `{"value": <it>}` (`asRecord`). Repairs made
  before execution (string `"2"` for an integer, dropped unknown keys, `bash` → `shell`) are **not** written back:
  the sent-back text is the model's.

**Tool results.** The text of the stored result: one text part as is; several parts joined by `"\n"`
(`openai-chat.ts` `lowerToolMessages`); a failure as the compact JSON of `{error: {type, message}, content: [...]}`
(`ai/src/protocols/shared.ts:310-320`, `to-llm-message.ts:139-149`). Wording per tool: `tool-results.md`.

## The stream reader (`openai-chat.ts` `step`, `finishEvents`; `ai/src/route/framing.ts`)

- SSE frames by Effect's decoder: blank-line separated events, `data:` lines joined with `"\n"`; frames that are empty,
  `null` or `: keepalive` skipped; `[DONE]` ends the stream (OpenCode then drops the connection: the board's "hangs up
  right after every answer", 15,106 calls).
- Each frame is JSON (`OpenAIChatEvent`); an `error` member fails the reply (classified: context overflow, rate limit…).
- Reasoning: per frame, the first of (configured field, `reasoning_content`, `reasoning`, `reasoning_text`) with
  non-empty text; one reasoning block per reply; the first field seen is remembered for the replay.
- Text: `content` (and `refusal`) deltas into one text block.
- Calls: by `index`, else by `id`, else by batch position or the latest call; the first `id` and `name` win, argument
  fragments concatenate. A call still missing its id or name at the finish fails the reply (unless the finish is
  `length` or `content_filter`); a call delta after the finish fails it too.
- Finish: `stop`/`end` → stop, `tool_calls`/`function_call` → tool-calls, `length`, `content_filter`, `error` and
  `network_error` fail; **no finish_reason at all fails the reply** ("stream ended without finish_reason").
- Usage from `usage` or `choices[0].usage`, mapped to OpenCode's counts (`mapUsage`): input = `prompt_tokens`, cache
  read = `prompt_tokens_details.cached_tokens` (or the other providers' fields), cache write =
  `prompt_tokens_details.cache_write_tokens` (KIT's `created_cache_tokens` isn't read), reasoning =
  `completion_tokens_details.reasoning_tokens`.

Unlike Hermes's reader, a text chunk that is `:` carrying a call's opening delta loses nothing (driver scenario
s5-quirks).

## Retries and recovery (`core/src/session/runner/llm.ts`, `step.ts`, `retry.ts`)

| Case | What goes out next |
|---|---|
| HTTP 5xx/429, unreachable host, a stream that broke before any output | the **same request again** after a backoff (2.35 s after a 500 in the driver); other 4xx are not retried |
| A stream that broke after output started | a synthetic user message `The previous response was interrupted. Continue from where you left off without repeating completed content.`, then a new request |
| finish `length` | a synthetic user message `Your last response hit the output token limit (stop reason: length). Do not apologize, recap, or repeat yourself. Break the remaining work into smaller pieces.`; three `length` replies in a row end the run |
| A 4xx that reads as context overflow | an overflow compaction (`compaction.md`), once per step |
| Step limit (none for `build`) | an assistant message with the max-steps prompt and `tool_choice: "none"` |

## Checked

Every request of driver scenarios s1–s8 (36) is rebuilt byte for byte by `harnesses/opencode/2.2.7/wire.ts`: tool
calls (single, parallel, non-ASCII, escapes, `2.0e1`, negative numbers), malformed and empty arguments, schema
failures, repaired arguments, unknown tools, a 500 retry, `reasoning` vs `reasoning_content`, whitespace text,
compactions. Not exercised: the synthetic continuation messages, `length` with incomplete calls, attachments,
`{"value": …}` arguments.
