# Qwen Code 0.25.2: request assembly

Source: tag `v0.25.2`, `packages/core/src/core/llm-chat.ts` (history, curation, request-only parts),
`core/openaiContentGenerator/{converter,pipeline,streamingToolCallParser,constants}.ts`,
`core/openaiContentGenerator/provider/default.ts`, `core/tokenLimits.ts`, `core/reasoning-effort.ts`,
`utils/retry.ts`. The bytes were checked by running the shipped bundle offline (README §Method): **the board trial's
requests 1–8 and its first memory-extraction request rebuild to the meter's byte counts exactly.**

## 1. Route

Harbor starts `qwen --yolo --auth-type openai --model <m> --openai-api-key … --openai-base-url <url> …`. Auth type
`openai` selects the OpenAI-compatible content generator; with a base URL that is neither DashScope, DeepSeek,
OpenRouter, ModelScope, Mistral, Cerebras, Fireworks, MiniMax, MiMo nor Z.AI (by host or model id), the provider is
`DefaultOpenAICompatibleProvider`. **Provider choice by model id:** a model id containing `deepseek` selects the
DeepSeek provider (different message flattening); `kit.glm-5.3-flash` stays on the default provider. Endpoint:
`POST <base>/chat/completions`, streamed. No model listing, probe or other request goes to the base URL before it.

## 2. Body: keys and order

Compact JSON (`JSON.stringify`, no spaces, non-ASCII unescaped), built in `pipeline.buildRequest` then the provider's
`buildRequest`:

```json
{"model":"kit.glm-5.3-flash","messages":[…],"reasoning_effort":"high","max_tokens":32000,"stream":true,"stream_options":{"include_usage":true},"tools":[…]}
```

| Key | Value and rule |
|---|---|
| `model` | the `--model` value verbatim |
| `messages` | §3 |
| `reasoning_effort` | **only when configured**: `settings.json` `model.generationConfig.samplingParams.reasoning_effort` is spread into the body as is (it sits before `max_tokens` because the sampling params are spread first). Harbor's adapter writes no settings, so a plain Harbor run sends **no effort at all** (key absent). For known GPT/Qwen/DeepSeek ids a capability profile would map `/effort` instead; not for this model. |
| `max_tokens` | `min(ceiling, window − promptTokens − max(10,000, 5% of window))`, floored at `min(4,000, window − prompt)` (`clampOutputTokensToWindow`). Ceiling: `samplingParams.max_tokens`, else `QWEN_CODE_MAX_OUTPUT_TOKENS`, else the model's output limit clipped to 64,000, else **32,000** for an unknown model. Window: `generationConfig.contextWindowSize`, else the model catalog, else **200,000**. `kit.glm-5.3-flash` and the board's `zai-org/GLM-5.3-Flash:zai-org` are unknown (`normalize()` keeps `kit.glm-5.3-flash` and reads the board id's `:zai-org` suffix as the model), so 32,000 until the prompt passes 158,000 tokens, then falling. `promptTokens` is the provider-reported count of the last request plus an estimate of what was added: **a rebuild must compute it from `usage` the same way.** |
| `stream`, `stream_options` | `true`, `{"include_usage":true}` |
| `tools` | the declared tools (`tools-0.25.2.json`), only when non-empty; no `tool_choice` |

Absent: `temperature`, `top_p`, `parallel_tool_calls`, `store`, `metadata`, `user`. `extra_body` from settings would
be spread last. Compaction and the cold summary path change `max_tokens` (20,000) and drop `reasoning_effort` /
`tools` (`compaction.md`).

## 3. Messages

| Message | Shape |
|---|---|
| system | `{"role":"system","content":"<string>"}` |
| user | `{"role":"user","content":[{"type":"text","text":…},…]}`: **always a parts array**, one part per Gemini text part (no joining) |
| assistant | `{"role":"assistant","content":<text or "" or null>,"tool_calls":[…],"reasoning_content":"…"}` in this key order. `content` is the joined text parts; `""` when there is reasoning but no text, `null` when there is neither (tool-call-only turn); `tool_calls` only when present; `reasoning_content` only when non-empty |
| tool call | `{"id":"<provider id>","type":"function","function":{"name":"…","arguments":"<JSON.stringify(args)>"}}` |
| tool | `{"role":"tool","tool_call_id":"<id>","content":[{"type":"text","text":"<result>"}]}`: **a parts array**, also for one text; `content:""` (string) for an empty result |
| request-only memory catalog | a trailing `{"role":"user","content":[{"type":"text","text":"<system-reminder>…"}]}` after the tool messages (`prompt-assembly.md` §4) |

- **Reasoning replay:** every earlier assistant turn carries its reasoning back as `reasoning_content` (the `thought`
  parts joined with `""`). The default provider mirrors it into `reasoning` only for Qwen3 models; not for GLM.
  Thoughts are kept for the whole run (until compaction).
- **Argument text:** the stream's argument fragments are parsed into an object (with repair: an unclosed string is
  auto-closed, other failures fall back to `safeJsonParse(…, {})`) and later re-serialised with
  `JSON.stringify(args)`: compact, keys in **parse order**, non-ASCII as is, `/` unescaped. Parse order is the model's
  key order except that JavaScript puts integer-like keys (`"0"`, `"12"`) first in ascending order. A repaired or
  unparseable argument string is therefore sent back as its repaired/`{}` form, not the model's raw text.
- **Call ids:** the provider's ids are kept (`call_<n>` only if a call has none); duplicates of the same id inside one
  Content are dropped; orphaned tool calls (no result) and orphaned results are cleaned before sending
  (`cleanOrphanedToolCalls`), and consecutive assistant messages are merged (`mergeConsecutiveAssistantMessages`,
  reasoning joined too).
- **Images:** read_file images go into a separate user message after the tool messages (`splitToolMedia`) when the
  model is believed to take images; for `kit.glm-5.3-flash` the modality guess is text-only, so images are replaced
  by an `[Unsupported image file …]` text (the board's note).
- Assistant text has `<think>`-style tags removed when a model leaks them into `content`
  (`contentOnlyThinkingTagLeaks`) before it is stored; the stored text is what is sent back.

## 4. One request in a run (example)

`example-request-0.25.2.json`: the first request for regex-log (Mouseion config: `kit.glm-5.3-flash`, effort high;
67,208 bytes as rendered in the scratchpad with long paths, 66,418 bytes with `/app`, `/root`, "Monday, October 19,
2026"), and the messages a synthetic second request adds after the first user message (assistant with reasoning and a
`run_shell_command` call, the tool message, the moved memory catalog). The second request's first user message has
lost its last part (the catalog); tools and system are unchanged.

Without settings (plain Harbor) the body has no `reasoning_effort` and is otherwise identical.

## 5. Headers

`User-Agent: QwenCode/0.25.2 (linux; x64)`, OpenAI SDK 5.11.0's `x-stainless-*` set (`arch`, `lang: js`, `os: Linux`,
`package-version: 5.11.0`, `retry-count`, `runtime: node`, `runtime-version: v22.x`), `accept: application/json`,
`content-type`, `authorization: Bearer <key>`; sent through Qwen's bundled undici (`fetch` pinned to undici's, a
dispatcher with no header/body timeouts). An outbound session-id header is added only for DashScope-like hosts
(`outbound-session-id.ts`), not here (checked: absent in the capture).

## 6. Streaming reader and per-reply clean-ups

- `StreamingToolCallParser` assembles tool calls from chunks: index collisions remapped, id-less continuation chunks
  routed by index, arguments repaired as above. A call with an id or arguments but no name is flagged
  (`hasNamelessToolCall`) and the stream treated as invalid (the exact recovery was not traced).
- `reasoning_content` or `reasoning` deltas become `thought` parts; text deltas text parts.
- A reply with tool calls whose arguments were cut off (`finish_reason: length`) is marked incomplete
  (`incomplete-tool-call-args.ts`); invalid streams (`invalid-stream-error.ts`: no content, no calls) are retried.
  **Not traced line by line:** the exact texts and re-send rules of these recovery paths; they are the first thing
  a scripted-model check should provoke (`plan-automation.md` §3 step 3).
- Retries: the OpenAI SDK's own `maxRetries: 3`, inside Qwen's `retryWithBackoff` (7 attempts, 1.5 s doubling to
  30 s, jitter) for 429/5xx/network errors; the board saw up to 20 attempts. A stream is abandoned after 240 s without
  a chunk (`DEFAULT_STREAM_IDLE_TIMEOUT_MS`) and after 900 s in total (`DEFAULT_STREAM_MAX_LIFETIME_MS`); the
  board's re-sends after ~245 s match. Re-sent requests are byte-identical except `x-stainless-retry-count`.

## 7. Turn limits

No step cap by default: an adaptive per-turn tool-call cap of 100 that halts only on repetition, hard backstop 1,000
(`model.maxSessionTurns` unset). Loop detection (repeated identical calls or sentences) is local (no model call). The
next-speaker check (a side query after a text-only turn) is **off by default** (`skipNextSpeakerCheck: true`).
