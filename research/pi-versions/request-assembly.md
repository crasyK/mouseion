# pi: the Chat Completions request (custom `openai-completions` provider)

Source: `packages/ai/src/api/openai-completions.ts` (`buildParams`, `convertMessages`, `convertTools`, `detectCompat`,
`getCompat`, `createClient`), `packages/ai/src/api/simple-options.ts`, `packages/ai/src/api/transform-messages.ts`,
`packages/ai/src/models.ts` (`clampThinkingLevel`), `packages/ai/src/utils/estimate.ts`, `packages/ai/src/utils/identity.ts`
(1.5.2+) or `utils/pi-user-agent.ts` (1.2.0). All three tags read; the shipped bundles were checked for the
version-specific code (for example `requiresToolsWithToolHistory` is absent from the 1.2.0 bundle and present in 1.5.2/1.6.0;
`supportsDeveloperRole:isOpenAI` only in 1.6.0).

`example-request-1.5.2.json` shows a first request and the messages of a second one with keys in pi's order.

## The provider as the leaderboard and Harbor configure it

Harbor's Pi adapter writes `models.json` to `PI_CODING_AGENT_DIR=/tmp/harbor-pi-agent`:

```json
{"providers": {"harbor-endpoint": {"baseUrl": "<endpoint>", "apiKey": "$<ENV>", "api": "openai-completions",
  "models": [{"id": "<model>", "reasoning": true, "thinkingLevelMap": {"xhigh": "xhigh"},
              "maxTokens": <max_output_tokens>, "contextWindow": <context_window>}]}}}
```

(`reasoning` only when the effort is not `off`; `thinkingLevelMap` only for `xhigh`/`max`; limits only when given.)
The leaderboard's `HFPi` adds `compat: {supportsDeveloperRole: false, supportsReasoningEffort: true}`, `contextWindow`,
`maxTokens` and `input` modalities. Without limits pi assumes `contextWindow` 128000 and `maxTokens` 16384
(`provider-composer.ts`, all three versions) and text-only input.

## Resolved compat for a custom host (not openai.com, openrouter, zai, deepseek, …)

| Flag | 1.2.0 | 1.5.2 | 1.6.0 | Effect |
|---|---|---|---|---|
| supportsStore | true | true | true | `"store": false` is sent |
| supportsDeveloperRole | **true** | **true** | **false** | system prompt role (`developer` only if also `model.reasoning`); the leaderboard forces false |
| supportsReasoningEffort | true | true | true | `reasoning_effort` |
| supportsUsageInStreaming | true | true | true | `stream_options: {include_usage: true}` |
| maxTokensField | max_completion_tokens | same | same | |
| supportsStrictMode | false | false | false | no `strict` key; schemas sent as-is |
| thinkingFormat | openai | openai | openai | plain `reasoning_effort` |
| requiresToolsWithToolHistory | (n/a: always on) | false | false | `"tools": []` when no tools but tool history (1.2.0 only) |
| requiresNonNullAssistantContent | (n/a) | false | false | `content: null` on tool-call-only assistant turns |
| supportsMidConvoSystemMessages | false | false | false | one folded system message |
| sendSessionAffinityHeaders | false | false | false | no session headers |
| prompt_cache_key | not sent | not sent | not sent | only for api.openai.com or long retention + support |

All flags can be overridden in `models.json` `compat`.

## Body

Keys in the order pi builds them (undefined values are dropped by `JSON.stringify`):

1. `model`
2. `messages`
3. `stream: true`
4. `stream_options: {"include_usage": true}`
5. `store: false`
6. `max_completion_tokens` (see below)
7. `temperature`: only if set by a caller; pi's CLI never sets it
8. `tools` (OpenAI function tools, order read, bash, edit, write; `tools-<version>.json`)
9. `tool_choice`: never set by the CLI
10. `reasoning_effort` (see below)
11. `samplingParams` from `models.json` (`samplingParams`, `samplingParamsByThinkingLevel`), merged last

Not sent: `top_p`, `parallel_tool_calls`, `seed`, `user`, `metadata`, `prompt_cache_key`, `strict`.

## max_completion_tokens

`clampMaxTokensToContext(model, context, model.maxTokens)`, where `input` = `estimateContextTokens(context)`:
the last successful assistant message's reported `usage.totalTokens` (input+output+cacheRead+cacheWrite) plus
`ceil(chars/3.5)` for every later message (system: prompt text plus JSON of declared tools; images 4800 chars);
with no usage yet, the whole context by chars/3.5. `estimate.ts` is identical in the three versions.

- **1.2.0:** `min(maxTokens, max(1, contextWindow − input − 4096))`
- **1.5.2 = 1.6.0** (changelog ai 1.5.1, #10497): `margin = max(4096, ceil(0.15·input))`;
  `room = contextWindow − input − margin`; if `room < 32768` then `room = min(32768, contextWindow − input − 4096)`;
  result `min(maxTokens, max(1, room))`.

The two formulas give the same value whenever `model.maxTokens ≤ 32768` (including pi's default 16384). They differ
only for models configured with more than 32768 output tokens, late in a long context. The value depends on the
server's reported usage, so a replay must feed back the recorded usage chunks.

Compaction summaries (see `compaction.md`) use a different `maxTokens` in 1.2.0.

## Thinking (`--thinking`)

`clampThinkingLevel`/`getSupportedThinkingLevels` (identical in the three): with `model.reasoning` true, levels
`off, minimal, low, medium, high` are available; `xhigh` and `max` only if `thinkingLevelMap` maps them; an unavailable
level clamps up, then down (so `xhigh` without a map becomes `high`). Then `reasoning_effort = thinkingLevelMap[level] ?? level`.

| `--thinking` | request |
|---|---|
| off (or `model.reasoning` false) | no `reasoning_effort` key (unless `thinkingLevelMap.off` is a string) |
| minimal / low / medium / high | `"reasoning_effort": "<level>"` |
| xhigh / max | the mapped value if mapped (Harbor maps it to itself), otherwise `"high"` |

No thinking budget field is sent (`thinkingTokenBudgetField` unset). `chat_template_kwargs` only with
`compat.thinkingFormat` `qwen-chat-template`/`chat-template` (not the default).

## Messages

- **System:** `{"role": "system", "content": <prompt>}` (or `developer`, see compat). One message.
- **User:** `{"role": "user", "content": [{"type": "text", "text": …}, {"type": "image_url", "image_url": {"url": "data:<mime>;base64,…"}}]}`;
  empty text parts are dropped; images replaced by `(image omitted: model does not support images)` for text-only models.
- **Assistant:** `{"role": "assistant", "content": <text or null>, "<reasoning field>": <thinking>, "tool_calls": [...]}`.
  - `content`: all non-blank text blocks joined with `""` as a string; `null` if none.
  - **Earlier reasoning is sent back** (all three versions) for replies from the same model: the thinking text of all
    non-empty thinking blocks joined with `"\n"`, under the field name the server streamed it in
    (`reasoning_content`, `reasoning` or `reasoning_text`; pi stores that name as the block's signature). Thinking from a
    different model: converted to plain text in 1.2.0, dropped in 1.5.2/1.6.0 (changelog 1.3.0). Irrelevant within one
    single-model run.
  - `tool_calls[].function.arguments` is `JSON.stringify` of pi's **parsed** arguments, not the model's raw text: key
    order is kept, whitespace normalised. Malformed arguments: 1.2.0 keeps whatever a repairing partial parse
    recovered; 1.5.2/1.6.0 store `{}` (sent as `"{}"`) and the tool result reports the error (see `tool-results.md`).
  - An assistant message with neither content nor tool calls is skipped.
- **Tool result:** `{"role": "tool", "content": <text>, "tool_call_id": <id>}`. Text blocks joined with `"\n"`.
  Empty text: `(see attached image)` if there are images, else `(no tool output)`. **Whitespace-only text** (for example
  `"\n"`): sent as-is in 1.2.0, replaced by `(no tool output)` in 1.5.2/1.6.0 (changelog ai 1.4.0, #8720).
  Images from tool results (vision models only) follow all tool messages of the turn as one user message
  `[{"type":"text","text":"Attached image(s) from tool result:"}, …image_url parts]`.

Tool-call ids pass through unchanged for a custom provider (only `|`-joined Responses ids are rewritten).

## Headers

- `Authorization: Bearer <apiKey>`, `Content-Type: application/json`, plus the OpenAI SDK's `X-Stainless-*` headers
  (bundled SDK `openai` 7.19.0 in 1.2.0 and 1.5.2, 7.59.0 in 1.6.0, so `X-Stainless-Package-Version` differs).
- `User-Agent`:
  - 1.2.0: `pi (<os.platform()> <os.release()>; <os.arch()>)`, e.g. `pi (linux 6.8.0-…; x64)`
  - 1.5.2/1.6.0: `pi/<version> (<process.platform>; node/<process.version>; <process.arch>)`, e.g. `pi/1.5.2 (linux; node/v22.19.0; x64)`
- No attribution headers for a custom host (they apply only to OpenRouter, NVIDIA NIM, OpenCode).
- `models.json` `headers` override all of these.

Headers are not tokens the model sees, but a proxy that replays requests should know they differ.

## Retries (same request sent again)

- Provider level (`retryProviderRequest`): HTTP 408/409/429/5xx and network errors, honouring `retry-after(-ms)` up to
  60 s; `maxRetries` from settings `retry.provider.maxRetries` (unset by default).
- Agent level (`agent-session`): on a retryable error message, up to 3 retries (`retry.maxRetries`), base delay 2000 ms
  exponential; the failed attempt is omitted from the model's context, so the retried request is byte-identical
  to the failed one. The set of error texts counted as retryable grew in 1.3.0, 1.4.0, 1.5.1 and 1.6.0
  (`changelog-excerpts.md`).
- Context overflow (provider error or a `length` stop below the model's limit): compact, then retry once.

## Parallel tool calls

Not requested. When the model returns several calls in one turn, pi runs them (tools may run concurrently) and sends
one `tool` message per call in call order.

## Prompt caching hints

None for a custom host: no `prompt_cache_key`, no `cache_control` (only for OpenRouter Anthropic models), no session
affinity headers. Cache warming (1.5.x setting `cacheWarming`, default `idle` in 1.5.2/1.6.0, `streaming` in 1.2.0)
needs the model's `promptCache` TTL and prices, which a custom model lacks, so it sends nothing.
