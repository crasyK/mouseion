# Kilo CLI 7.8.32: the request body

Captured from Kilo's own `kilo run` offline (`README.md`) and read in source: `session/llm.ts`, `session/llm/request.ts`,
`provider/transform.ts`, `session/message-v2.ts` (paths under `packages/opencode/src/`), and the Vercel AI SDK
packages it pins: `ai` 6.0.235, **`@ai-sdk/openai-compatible` 2.0.54 with Kilo's patch**
(`patches/@ai-sdk%2Fopenai-compatible@2.0.54.patch`: stream error chunks keep the whole error object, not just its
message; no wire change). Example: `example-request-7.8.32.json` (scenario `Fks1`).

## Transport

`POST <baseURL>/chat/completions` (`@ai-sdk/openai-compatible`'s chat model; `sdk.languageModel(id)` for a custom
provider id), compact `JSON.stringify` of the args object, `Authorization: Bearer <key>` from `{env:…}` in
`kilo.json`. Headers (not compared by a replay): `content-type: application/json`,
`user-agent: Kilo-Code/7.8.32 ai-sdk/provider-utils/4.0.33 runtime/bun/<bun>`, `http-referer: https://kilocode.ai`,
`x-title: Kilo Code` (`kilocode/const.ts` `DEFAULT_HEADERS`, for every provider but `anthropic`),
`x-session-affinity` and `x-session-id` (the session id; `kilo-gateway` headers only for the `kilo` provider).
OpenCode 1.18.26: no referer/title headers, `user-agent: opencode/…`. OpenCode 2.2.7: its own `x-opencode-*` set.

## Keys and their order

The AI SDK's `getArgs` (`@ai-sdk/openai-compatible/dist/index.mjs`, chat model) builds:

```
model, user, max_tokens, temperature, top_p, frequency_penalty, presence_penalty, response_format, stop, seed,
<provider options passed through (e.g. store)>, reasoning_effort, verbosity, messages, tools, tool_choice
```

then the streaming call appends `stream: true, stream_options: {include_usage: true}`; `undefined` members vanish.
With the wrapper's config (provider id `kit`, `reasoning: true`, `--variant high`) every main request is exactly:

```
{"model":"kit.glm-5.3-flash","max_tokens":32000,"reasoning_effort":"high","messages":[…],"tools":[…],
 "tool_choice":"auto","stream":true,"stream_options":{"include_usage":true}}
```

| Key | Value | Why |
|---|---|---|
| `max_tokens` | `32000` | `KiloLLM.outputTokens`: the model's output limit, or `OUTPUT_TOKEN_MAX` 32,000 for a model without one; dropped for `gpt-5` ids on openai-compatible; **absent for provider id `openai`** (then `store: false` comes instead, in the provider-options slot) |
| `reasoning_effort` | `"high"` | the session variant `high` (`--variant high`); `ProviderTransform.variants` gives `low/medium/high` → `{reasoningEffort}` only for a model with `capabilities.reasoning` (config `reasoning: true`). Without it no variant exists and the flag is silently ignored (scenario `ks1`) |
| `temperature`, `top_p` | absent | `temperature: false` for a config-only model; `topP` none for GLM |
| `tools` | 23 × `{type:"function",function:{name,description,parameters}}`, **sorted by name** (`Object.entries(tools).toSorted(localeCompare)`, `request.ts`); no `strict` (only `@ai-sdk/openai`/azure/bedrock-mantle get `strict:false`) | `tools-7.8.32.json` |
| `tool_choice` | `"auto"` whenever tools are present (AI SDK default); `"required"` for structured output; absent with no tools | |
| `stream_options` | `{"include_usage":true}` | `includeUsage` set by OpenCode's provider factory |

**Against OpenCode 2.2.7:** different stack, different key order (`max_tokens`, `reasoning_effort` before `messages`;
`tool_choice` added; no `strict`). **Against OpenCode 1.18.26:** same order and keys; 1.18.26 sends no
`reasoning_effort` for this model even with `reasoning: true` (`run-oc1.sh 1.18.26 scenarios/mr-reason.json`), Kilo's
`ProviderTransform.variants` adds the openai-compatible levels.

## Messages

`MessageV2.toModelMessagesEffect` → AI SDK `ModelMessage`s → `convertToOpenAICompatibleChatMessages`:

| Message | Wire form |
|---|---|
| system | one `{role:"system",content:<string>}` (`prompt-assembly.md`) |
| user | `{role:"user",content:[{type:"text",text:<task>},{type:"text",text:"\n\n<environment_details>…"}]}`: an **array** (the AI SDK keeps text parts as an array when there is more than one) |
| assistant | `{role:"assistant",content,reasoning_content?,tool_calls?}` in that key order |
| tool | `{role:"tool",tool_call_id,content}` per result, in call order, after its assistant message |

**Assistant messages.** `content`: the text, or **`null`** when the turn has calls and no text (OpenCode 1.18.26 and
MiMo send `""`; 2.2.7 also `null`); whitespace-only text with a call is kept (`"   "`). `reasoning_content`: the turn's
reasoning, sent back on **every** earlier assistant turn, always under `reasoning_content` (the AI SDK's converter
writes that name whichever field, `reasoning_content` or `reasoning`, it streamed in; 2.2.7 keeps the streamed
field's name); scenario `Fks1`. An empty reasoning is left out.

**Tool calls.** `{id, type:"function", function:{name, arguments}}`:
- `id`: the provider's id unchanged.
- `name`: as the model wrote it. Kilo's `experimental_repairToolCall` (`session/llm.ts:421`) lower-cases a name that
  matches a tool that way (`Read` → `read`, sent back repaired); anything else is **not** rewritten (Kilo's change:
  OpenCode 1.x rewrites the call to the hidden `invalid` tool, `{"tool":…,"error":…}`).
- `arguments` (**the argument text**): `JSON.stringify` of the parsed input: compact, the model's key order, raw
  non-ASCII, ECMAScript numbers (`2.0e1` → `20`) = Fausth's `model_order`. Special cases (scenario `Fks3-quirks`):
  empty text → `{}`; **text that isn't JSON → `{"value":"<the raw text>"}`**; JSON that isn't an object →
  `{"value":<it>}` (e.g. `{"value":[1,2]}`). OpenCode 1.14.19 sends a non-object raw (`[1,2]`); 1.18.26 and 2.2.7
  wrap it like Kilo; for unparseable text 2.2.7 sends `{}`.

**Tool results.** The tool's `output` string; a pruned result becomes `[Old tool result content cleared]`
(`compaction.md`); board notices may be appended (`BoardNotice.output`) when board activity happened. Errors are plain
text (`tool-results.md`), not 2.2.7's JSON envelopes. Images from `read` go in a following user message (not
exercised).

## The stream reader

The AI SDK's openai-compatible `doStream` (patched): SSE `data:` lines, `[DONE]` ends; `reasoning_content` (or
`reasoning`) deltas → one reasoning part; `content` → text; `tool_calls` deltas by `index`, the first `id`/`name`
win, arguments concatenate; a call is finished when the arguments parse as JSON or at the end of the stream; usage from
the last chunk (`prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`,
`completion_tokens_details.reasoning_tokens`). Finish reasons map to `stop`/`length`/`tool-calls`/`content-filter`/
`other`/`unknown`. From source, not exercised: a step whose finish is `tool-calls` or `unknown` continues the loop
(`session/prompt.ts`, `finished = finish && !["tool-calls","unknown"].includes(finish)`), so a stream without a
`finish_reason` likely leads to another request (OpenCode 2.2.7 fails the reply instead); `tool-calls` without any
call is downgraded to `stop` (`guardEmptyToolCalls`).

## Retries and recovery (`session/retry.ts`, `session/processor.ts`, `kilocode/session/processor.ts`)

| Case | What goes out next |
|---|---|
| HTTP 5xx, errors the SDK marks retryable (429), messages matching "too_many_requests"/"exhausted"/"unavailable"/overloaded | the **same request again** (`session/retry.ts` `retryable`), delay `2000 × 2^(n-1)` ms ±25 % jitter, capped at 30 s without `retry-after` headers (`RETRY_MAX_RETRIES` 5); context-overflow errors are not retried |
| finish `error` from the provider | turned into a retryable API error (`providerFinishError`) |
| finish `length` | the turn ends with a warning for the user (`lengthWarning`); nothing is sent to the model |
| a provider "context too long" error | an overflow compaction (`compaction.md`) only when a window is configured |
| an aborted/failed assistant at the next prompt | `recoverDanglingAssistant`/`recoverFailedAssistant` clean up stored parts (affects only `--continue`) |

## Checked

`Fks1`/`Fks3-quirks`: single and parallel calls, non-ASCII, `2.0e1`, empty/unparseable/non-object arguments, an
unknown tool, a wrong type, a missing file, a failing command, whitespace text beside a call, reasoning on every turn.
Not exercised: images, `length` finishes, retries. The `openai` provider id was run once (`ks1` with `run-kilo.sh …
openai --model=openai/kit.glm-5.3-flash`): same messages and tools, `store: false` in place of `max_tokens`, Chat
Completions (Kilo, unlike OpenCode 1.x and MiMo, doesn't force the Responses API for `openai` with the
openai-compatible package).
