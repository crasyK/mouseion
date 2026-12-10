# MiMo Code 0.1.17: the request body

Captured from MiMo's own `mimo run` offline (`README.md`) and read in source: `session/llm.ts`,
`session/prompt.ts`, `session/message-v2.ts`, `provider/transform.ts`, `util/tool-compat.ts` (paths under
`packages/cli/src/`), and the AI SDK it pins: `ai` 6.0.168 and **`@ai-sdk/openai-compatible` 2.0.41 with MiMo's patch**
(`patches/@ai-sdk%2Fopenai-compatible@2.0.41.patch`, 424 lines; not OpenCode's patch of the same version). Example:
`example-request-0.1.17.json` (scenario `Fms1`).

## Transport

`POST <baseURL>/chat/completions`, compact JSON, `Authorization: Bearer <key>` (`{env:OPENAI_API_KEY}` in Harbor's
config). Headers (not compared): `content-type: application/json`, `user-agent: mimocode/0.1.17
ai-sdk/provider-utils/4.0.23 runtime/bun/<bun>`, `x-session-affinity: <session id>`. OpenCode 1.14.19 sends
`user-agent: opencode/…` and the same affinity header.

**Provider id `openai` is impossible** with Harbor's default `--api-format openai_chat_completions`: MiMo keeps
OpenCode 1.x's custom loader that calls `sdk.responses(modelID)` for provider id `openai`, and the
openai-compatible package has no `responses`: the run dies before its first request (`TypeError: sdk.responses is
not a function`, `provider/provider.ts:326`; OpenCode 1.14.19 and 1.18.26 the same). Every capture uses provider id
`kit` (`harbor.md`).

## Keys and their order

The AI SDK's `getArgs` order (as for Kilo): `model, user, max_tokens, temperature, top_p, frequency_penalty,
presence_penalty, response_format, stop, seed, <passed-through provider options>, reasoning_effort, verbosity,
messages, tools, tool_choice`, then `stream, stream_options`. With provider `kit`, the model's
`variants: {high: {reasoningEffort: "high"}}` and `--variant high`, every main request is exactly:

```
{"model":"kit.glm-5.3-flash","max_tokens":128000,"reasoning_effort":"high","messages":[…],"tools":[…],
 "tool_choice":"auto","stream":true,"stream_options":{"include_usage":true}}
```

| Key | Value | Why |
|---|---|---|
| `max_tokens` | `128000` | the model's output limit, else `ProviderTransform.DEFAULT_OUTPUT_TOKEN_LIMIT` = 128,000 for a config-only model (1.x: 32,000) |
| `reasoning_effort` | `"high"` | `ProviderTransform.variants` takes **only the effort levels models.dev declares** (`capabilities.efforts`); a config-only model has none, so `--variant high` alone does nothing (scenario `ms1`). Config `variants` (`configuredVariants`) or the model's `options.reasoningEffort` add it; the latter also reaches the title |
| `temperature`, `top_p` | absent | config-only model |
| `tools` | 17, MiMo's registry order (not sorted), no `strict` | `tools-0.1.17.json` |
| `tool_choice` | `"auto"` (main and title) | |

**Against OpenCode 2.2.7:** different stack and order, `max_tokens` 128,000, `tool_choice`, no `strict`/`store`.
**Against 1.14.19:** same order; `max_tokens` 32,000 → 128,000; effort mapping rewritten.

## Messages

| Message | Wire form |
|---|---|
| system | one `{role:"system",content}` (parts joined by `\n\n`, `prompt-assembly.md`); the title request has **two** system messages |
| user | `{role:"user",content:[{type:"text",text:"\"<task>\"\n"}, {type:"text",text:"<system-reminder>\nSession environment:…"}, {type:"text",text:"<system-reminder>\nMemory paths…"}]}` |
| assistant | `{role:"assistant",content,reasoning_content?,tool_calls?}` |
| tool | `{role:"tool",tool_call_id,content}` per result, in call order |

**Assistant messages.** `content` is the text, or **`""`** on a tool-call turn without text (= 1.x; Kilo and 2.2.7:
`null`); whitespace text kept. `reasoning_content` on **every** earlier turn.

**Tool calls.** `id`: the provider's. `arguments`: `JSON.stringify` of the parsed input (`2.0e1` → `20`, the model's
key order) = Fausth's `model_order`. Failures before execution (scenario `Fms3-quirks`):
- **unparseable text or an unknown tool name** → the call is rewritten (as 1.x does) to the hidden tool **`invalid`**:
  name `invalid`, arguments `{"tool":"<name the model used>","error":"<AI SDK message>"}`, result `The tool call is
  invalid: <message>` (1.x: `The arguments provided to the tool are invalid: …`). A capitalised name (`Read`) is not
  repaired: it is an unknown tool (`Fms7-repair`).
- empty text → `{}`.
- **JSON that isn't an object** (`[1, 2]`) → the session **crashes**: the stored part fails MiMo's schema
  (`part.state.input: expected record, received array`), the run ends with an `error` event (`UnknownError`), Harbor's
  adapter raises. OpenCode 1.14.19 sent it back raw and answered a schema error.
- `util/tool-compat.ts` can repair argument keys (camelCase/snake_case/kebab aliases) through the AI SDK's
  `experimental_repairToolCall`, but only when the AI SDK's own validation fails; a `filePath` sent to `read`
  reaches the tool and is answered as a missing `file_path` (`Fms7-repair`), the text unchanged.

**Tool results.** The tool's output text (`tool-results.md`). After a context rebuild the history is replaced
altogether (`compaction.md`).

## The stream reader (AI SDK, patched)

MiMo's patch rewrites the tool-call delta handling: a call is accumulated by `index` and starts only once both `id`
and `name` have arrived (`||=`: the first non-empty values win); argument fragments concatenate; the last fragment that
parses as JSON is remembered (`lastValidDelta`); at the end of the stream a call without an `id` gets a generated one
and a call without a name throws `Expected 'function.name' to be a string.`; Gemini `thought_signature`s are kept.
It also adds audio and video content parts. `reasoning_content`/`reasoning` deltas, usage, finish reasons as in the
stock SDK. Not exercised beyond the scripted replies.

## Retries and recovery (`session/retry.ts`)

From the constants (logic not traced in detail): delays `2000 × 2^(n-1)` ms, 10 % jitter, 30 s cap without
headers, and retry **deadlines** instead of a count (`REQUEST_RETRY_DEADLINE_MS` 30 s, `STREAM_RETRY_DEADLINE_MS`
10 min, `SERVER_RETRY_DEADLINE_MS` 15 min); per MiMo's history a 400 is retried only for upstream processing failures.
A retry sends the same request again. Loop detectors add reminders (`prompt-assembly.md`).

## Checked

`Fms1`, `Fms3-quirks`, `Fms7-repair`, `ms1`, `mr-variants`, `mr-options`: body keys and order, effort
placement (main only with variants; main and title with `options`), user parts, `""` content, reasoning on every
turn, argument text, the `invalid` rewrite, the crash. Not exercised: images, audio/video, `length` finishes, retries.
