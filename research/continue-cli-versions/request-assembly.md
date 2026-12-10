# Continue CLI 1.5.47: request assembly

Source: `extensions/cli/src/stream/streamChatResponse.ts`, `.helpers.ts`, `handleToolCalls.ts`, `config.ts`;
`core/util/messageConversion.ts`; `packages/openai-adapters/src/apis/OpenAI.ts`; `packages/fetch/src/fetch.ts` (all at
`d3f60ba`); captures `cntools`, `wrapper`, `cnshapes`, `cnempty`, `cnerrors`. `example-request-1.5.47.json` is the 5th
request of `wrapper` (the wrapper's config, `harbor.md` §2), `${CWD}` and `${DATE}` for the host values.

## 1. Transport

- `POST {apiBase}/chat/completions` through the bundled OpenAI SDK 5.23.2 (`OpenAIApi`), its `fetch` replaced by
  `customFetch(requestOptions)` → `@continuedev/fetch` (node-fetch with proxy support from `HTTP(S)_PROXY`/`NO_PROXY`,
  CA handling, `extraBodyProperties`).
- Headers in the order received: `accept: application/json`, `accept-encoding: gzip, deflate, br`,
  `authorization: Bearer <apiKey>`, `content-length`, `content-type: application/json`, **`user-agent: ls/JS 5.23.2`**
  (the SDK's `<class name>/JS <version>` after minification), `x-stainless-arch: x64`, `x-stainless-lang: js`,
  `x-stainless-os: Linux`, `x-stainless-package-version: 5.23.2`, `x-stainless-retry-count: 0` (1, 2 on SDK retries),
  `x-stainless-runtime: node`, `x-stainless-runtime-version: v22.23.1`, `Host`, `Connection: keep-alive`. No
  `x-continue-unique-id` (the CLI has a helper that would add it and a `Continue-CLI/<v>` user agent, but `createLlmApi`
  never calls it).
- Body: `JSON.stringify` (compact, UTF-8 not escaped); re-parsed and re-stringified once more when
  `extraBodyProperties` is set.

## 2. Body

Keys: **`model, messages, stream, tools, stream_options`**, then the `extraBodyProperties` keys in config order.

| Key | Value | Why |
|---|---|---|
| `model` | `kit.glm-5.3-flash` | the config's `model` |
| `messages` | §3 | |
| `stream` | `true` | always |
| `tools` | 11 (`--auto`), `{"type":"function","function":{"name","description","parameters"}}`, no `strict` | `getRequestTools` → permission filter → `convertToolToChatCompletionTool` |
| `stream_options` | `{"include_usage":true}` | `OpenAIApi.modifyChatBody` |
| `reasoning_effort` | `"high"` | only from the config's `requestOptions.extraBodyProperties` (our wrapper) |

`getDefaultCompletionOptions` spreads `max_tokens`, `temperature`, `frequency_penalty`, `presence_penalty`, `top_p`
from `defaultCompletionOptions`; all are `undefined` without them and `JSON.stringify` drops them. Not sent:
`tool_choice`, `parallel_tool_calls` (only for `api.openai.com`), `max_completion_tokens` (only DeepSeek reasoner and
`api.openai.com`). A base URL of exactly `https://api.openai.com/v1/` would also turn `system` into `developer` for
o-/gpt-5 models; not ours.

The tool list is recomputed every iteration (permissions, MCP), the system message re-fetched; both were identical
across the five requests of `cntools`.

## 3. Messages

`[system, user(task), (assistant, tool…)*]` from the unified history (`convertFromUnifiedHistory`):

- **assistant**: `{"role":"assistant","content":"<text>","tool_calls":[…]}`; `content` is `""` when the reply had no
  text (never `null`); `tool_calls` items `{"id","type":"function","function":{"name","arguments"}}` (+
  `extra_content` if a provider streamed one). **No reasoning field**: `reasoning_content` deltas are never stored.
  `<think>…</think>` inside `content` would stay as text (`--silent` strips it only from the printed answer).
- A reply with text and no calls is stored only if the text is non-empty; it ends the turn (the run, in `-p`).
- **tool**: `{"role":"tool","content":"<text>","tool_call_id":"<id>"}`, one per call, in call order;
  `"Tool cancelled"` for a call without output.
- Ids are kept as streamed. A delta without an id is mapped by its `index` to the id seen first.

## 4. Argument text of earlier calls

`processToolCallDelta` appends each delta to `argumentsStr` and, after every delta, tries `JSON.parse(argumentsStr)`;
a success replaces `arguments`. `handleToolCalls` stores `JSON.stringify(tc.arguments)`. So:

| Model sent | History carries |
|---|---|
| `{"timeout": 30, "command": "echo hello; seq 1 3"}` | `{"timeout":30,"command":"echo hello; seq 1 3"}` (model order, compact) |
| `{"new_string": "2nd", …, "replace_all": false}` | as sent, compact |
| `{"command": "echo ü…", "timeout": 30.0, "x": 1e2, "big": 12345678901234567890, "command": "echo dup"}` | `{"command":"echo dup","timeout":30,"x":100,"big":12345678901234567000}` (duplicate: first position, last value; ECMAScript numbers) |
| `[1, 2]` | `[1,2]` |
| `not json at all`, `{"filepath": "notes.txt"` (cut off), `` (empty) | `{}` |
| `{"arguments": {"filepath": "notes.txt"}}` | as sent (no unwrapping) |

That is Fausth's **`model_order`** for every text that parses, and `{}` for text that never parsed (the initial
value). One stream-dependent corner: if a prefix of the text parsed mid-stream and the final text does not, the last
parsed prefix is kept.

## 5. Streaming

SSE through the SDK; `content` deltas concatenated; `tool_calls` deltas grouped by id (index → id map); `usage` from
the final chunk; everything else (reasoning, refusal) ignored. `finish_reason` is not consulted: the loop continues
whenever calls were collected.

## 6. Retries and errors

`cnerrors`: a 500 and a 429 were retried by the OpenAI SDK (`x-stainless-retry-count` 1 after 0.39 s, 2 after
1.21 s), the 400 ended the run: `{"status":"error","message":"400 bad request"}`, exit 1. Bodies identical. Around the
SDK, the CLI's `withExponentialBackoff` retries 429/502/503/504, `ECONNRESET`/`ENOTFOUND`/`ETIMEDOUT`/`EPIPE`/
`ECONNREFUSED` and `server_error`/`rate_limit_exceeded` types up to 10 times (1 s × 1.6ⁿ with jitter, ≤ 30 s),
re-creating the stream (each attempt again with retry count 0).
