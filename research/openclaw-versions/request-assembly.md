# OpenClaw 2026.11.1: request assembly (Chat Completions)

Transport: `packages/ai/src/transports/openai-completions-transport.ts` (OpenAI SDK `openai@7.28.0`, `client.chat.completions.create`,
streamed); parameters `openai-completions-params.ts`; messages `openai-completions-messages.ts` (pi-ai lineage);
compat flags `openai-completions-compat.ts`. Captured bodies: `example-request-2026.11.1.json`.

## 1. Which API

Harbor's config has `models.providers.openai` with `baseUrl`, `apiKey: "${OPENAI_API_KEY}"` and
`models: [{id, name}]`, and **no `api` field** unless Harbor got `--api-format`; OpenClaw then sends **Chat
Completions** to the custom `baseUrl` (captured: `POST …/v1/chat/completions`). `api: "openai-responses"` (Harbor's
`--api-format openai_responses`) would switch to Responses; the board set `api: "openai-completions"` explicitly.

## 2. Body keys, in order

| Key | Harbor's config | Board config (`reasoning: true`, `maxTokens`, `--thinking high`) |
|---|---|---|
| `model` | `"kit.glm-5.3-flash"` | same |
| `messages` | §3 | same shape |
| `stream` | `true` | `true` |
| `tools` | 13 functions (`tools-2026.11.1.json`) | 15 (`tools-2026.11.1-board.json`) |
| `tool_choice` | `"auto"` | `"auto"` |
| `max_completion_tokens` | **8192** (OpenClaw's default when the model entry has no `maxTokens`) | the entry's `maxTokens` (131072); lowered automatically near the window (one eighth of the declared maximum, 16–2,048, is the floor for tool requests; docs `concepts/compaction.md`) |
| `reasoning_effort` | absent (thinking unavailable: the model entry isn't `reasoning: true`) | `"high"` (`--thinking high`; the board maps `xhigh`/`max` to OpenClaw's `ultra`) |

No `stream_options`, `temperature`, `top_p`, `parallel_tool_calls`, `store`, `prompt_cache_key` or `user`. Wire:
`JSON.stringify` (compact) via the SDK (as a `Blob`); 66,523 bytes (Harbor) and 72,893 bytes (board) for the first
request.

Tools: `{"type":"function","function":{"name","description","parameters"}}` with TypeBox-emitted schemas
(`type`, `required`, `properties`, then options; per-property `description`, `maxLength`, `patternProperties` …), in
the order of `tools-*.json` (alphabetical here). `strict` is not sent.

## 3. Messages

| # | Role | What |
|---|---|---|
| 0 | `system` (or `developer` with `compat.supportsDeveloperRole`) | `system-prompt-2026.11.1.txt` |
| 1 | `user` | timestamped task + `Runtime:` line (`prompt-assembly.md` §3) |
| 2 | `user` (or `developer`) | "OpenClaw runtime context:" (`isRuntimeContextMessage`) |
| … | `assistant` | `content`: the reply text joined with `\n`, or `null` when there is none (`""` with `compat.requiresAssistantAfterToolResult`); `tool_calls: [{id, type:"function", function:{name, arguments: JSON.stringify(parsedArguments)}}]`; thinking (see below) |
| … | `tool` | `{role:"tool", content, tool_call_id}` per call, in call order; `content` = the result's text, or a media placeholder, or `(no output)`; `name` only with `compat.requiresToolResultName`; images go into an extra `user` message "Image(s) from tool result #n (name):" + `image_url` parts when the model takes images |

- **Argument text**: re-serialised from the parsed object, key order as parsed (= Fausth's `model_order`, as pi).
- **Assistant messages** with neither text nor calls are dropped; whitespace-only text and empty thinking are
  ignored.
- **Reasoning**: a thinking block goes back under the field name recorded as its signature (e.g.
  `reasoning_content`) when it has one, or as text with `compat.requiresThinkingAsText`; with
  `compat.requiresReasoningContentOnAssistantMessages` and `reasoning: true` an empty `reasoning_content: ""` is
  added. The board found that as shipped OpenClaw sends **no** earlier reasoning back to a custom endpoint and kept
  it that way (Space `docs/decisions.md`, 2026-11-08); its hidden variant set the compat flag. Not exercised here.
- **Tool call ids**: the provider's, unless the prepared-request suffix path normalises them
  (`normalizeToolCallId`); cut or rewritten only for providers that need it (source; not exercised).
- **Surrogates** are sanitised in every text (`sanitizeSurrogates`).

## 4. Headers (captured)

`accept: application/json`, `authorization: Bearer <key>`, `content-type: application/json`,
`traceparent: 00-<32 hex>-<16 hex>-01` (random per request), `user-agent: OpenAI/JS 7.28.0`, `x-stainless-arch`,
`x-stainless-lang: js`, `x-stainless-os: Linux`, `x-stainless-package-version: 7.28.0`, `x-stainless-retry-count: 0`,
`x-stainless-runtime: node`, `x-stainless-runtime-version: v24.x`. Session-affinity headers only for opencode
providers.

## 5. Failed requests: the next attempt is a new conversation step

A request that fails (here: connection refused) is not re-sent unchanged. The run records the failure and the next
attempt appends two user messages to the history (captured, `first-messages-2026.11.1.txt` messages 3–4):

```text
[${WEEKDAY} ${DATE} ${HH:MM} ${TZ_ABBR}] Continue the current task from the existing transcript, preserving completed work and the user's constraints. Use recorded tool results to determine what completed. Before retrying an action with an unknown outcome, inspect its state. If the recorded results already satisfy the remaining request, report them without additional tool calls. Do not restart the task or repeat completed actions.
```

followed by a fresh "OpenClaw runtime context:" message. Each attempt grows the body by 1,083 bytes; eight attempts
were seen in 90 s (gaps 2.9, 2.1, 2.5, 7.7, 10.6, 17.4, 30.4 s) under connection errors, before the model-fallback chain
gave up. Source: `src/agents/embedded-agent-runner/run/session-prompt-state.ts`. The board saw the same with HTTP
errors: re-sends ~1.3 KB larger, first delays 4.4, 2.3, 5.8 s, at most 3 attempts per episode
(`board-trajectories/wire/README.md`). The SDK's own retry counter stays 0.

## 6. Other requests

- `POST <baseUrl>/embeddings` (memory search), `side-calls.md`.
- Compaction summary requests: same endpoint, separate fresh context (`compaction.md`).

**Update 2026-11-26:** see README.md, "Corrections and additions" (OpenClaw's own loop run offline).
