# Kimi Code 2.2.0: request assembly

Source: tag `@moonshot-ai/kimi-code@2.2.0`; the live path is `packages/agent-core-v2/src/human/llm/requester/bases/openai/`
(`requester.ts` `prepareOpenAIRequest`, `format.ts` `assembleOpenAIRequest`, `lower.ts`, `reasoning-key.ts`), with
`human/llm/requester/bases/tool-call-id.ts`, `agent/contextMemory/toolResultRender.ts`, `human/llm/requester/retry.ts`.
(`packages/kosong/src/providers/openai-legacy.ts` is an older provider that the CLI does not use; its key order
differs.) Checked by running the shipped `dist/main.mjs` offline: **the board trial's six requests rebuild to the
meter's byte counts exactly** (README §Verification).

## 1. Route

Harbor sets `KIMI_MODEL_PROVIDER_TYPE=openai`, `KIMI_MODEL_BASE_URL`, `KIMI_MODEL_API_KEY`, `KIMI_MODEL_NAME`: an
environment-defined model (`__kimi_env_model__`) on the OpenAI Chat Completions requester. `POST <base>/chat/completions`,
streamed, through the OpenAI SDK 6.34.0 with the global `fetch` (`maxRetries: 0`: Kimi retries itself). Nothing is
requested before it (no model list, no probe).

## 2. Body: keys and order

```json
{"model":"kit.glm-5.3-flash","messages":[…],"tools":[…],"stream":true,"stream_options":{"include_usage":true},"prompt_cache_key":"session_<uuid>","reasoning_effort":"high"}
```

| Key | Rule |
|---|---|
| `model` | `KIMI_MODEL_NAME` |
| `messages` | §3 |
| `tools` | every non-deferred tool, `{"type":"function","function":{"name","description","parameters"}}`; absent when none |
| `stream`, `stream_options` | always `true`, `{"include_usage":true}` |
| `prompt_cache_key` | **the session id** (`session_<uuid4>`), new per run: a random host value in every request body |
| `reasoning_effort` | when thinking is enabled with an effort: `config.toml` `[thinking] enabled = true, effort = "high"` → `"high"`. Without thinking enabled nothing on the first request; once the history holds reasoning (`think` parts) Kimi adds the think-history default (`encodeOpenAIThinkHistoryKwargs`, `"medium"` per the board's adapter note). `KIMI_MODEL_THINKING_EFFORT` alone does **not** enable thinking (checked: no effort on the first request) |
| `max_tokens` / `max_completion_tokens` | **absent** on main requests unless `KIMI_MODEL_MAX_OUTPUT_SIZE` (or a catalog cap) is set; `max_completion_tokens` for OpenAI o-series/GPT-5 ids. The compaction request carries one (`compaction.md`) |

The kwargs (`prompt_cache_key`, `reasoning_effort`, a cap, `response_format`, extra params) are spread after
`stream_options`, undefined ones removed. No `temperature`, `top_p`, `tool_choice`, `parallel_tool_calls`.

## 3. Messages (`lower.ts`)

| Message | Shape |
|---|---|
| system | `{"role":"system","content":"<prompt>"}` |
| user | `{"role":"user","content":"<text>"}`: a string when the message is one text part; an array of parts otherwise (images) |
| assistant | `{"role":"assistant","content":<text>,"tool_calls":[…],"<reasoning key>":"<reasoning>"}`. `content` is the text, or `null` when there is none and there are tool calls, or `""` when there is reasoning but neither text nor calls; `tool_calls` omitted when empty; the reasoning key only when the message has `think` parts |
| tool call | `{"id":"<id>","type":"function","function":{"name":"<n>","arguments":"<the model's raw argument text>"}}` |
| tool | `{"role":"tool","tool_call_id":"<id>","content":"<rendered result>"}` (string; `tool-results.md`) |

- **Reasoning replay:** every earlier assistant turn's reasoning goes back (`thinkingKeep: "all"` in the board's
  `llm.request` events), under the key it **arrived** with: each `think` part is stamped with its source field
  (`reasoningKey`), and the part is sent back under that name. The board's HF route streamed `reasoning`, so the
  board's requests carry `"reasoning"`; **KIT streams `reasoning_content`** (pi's and Hermes's recordings), so Mouseion's
  will carry `"reasoning_content"`. Unstamped parts use the endpoint's detected dialect, default `reasoning_content`.
  Hidden think parts are dropped; encrypted reasoning goes as `reasoning_details`.
- **Argument text: verbatim.** The arguments string the stream assembled is sent back exactly as received
  (`arguments ?? ''`), not parsed and re-serialised. KIT's GLM tool parser emits `{"command": "git status"}` (Python's
  `", "` / `": "` separators), so Kimi sends that back with the spaces, where pi would send `{"command":"git status"}`.
  A broken argument string goes back broken.
- **Call ids:** kept when they match `[A-Za-z0-9_-]{1,64}`; otherwise each bad character becomes `_`, the id is cut
  to 64, and collisions get `_2`, `_3` … (`tool-call-id.ts`). KIT's `chatcmpl-tool-<hex>` ids pass unchanged. A
  streamed call without an id gets `crypto.randomUUID()`.
- **Images:** tool-result images move into a following user message (`TOOL_RESULT_MEDIA_PROMPT` + image parts); the
  tool message keeps a placeholder.

## 4. Example

`example-request-2.2.0.json`: the first request (Mouseion config, 89,515 bytes as rendered with the long scratchpad cwd; the
board-like render with `/app` is 89,429 bytes, the board's exact size) and a synthetic second turn: the assistant message (text,
a `Bash` call with KIT-style argument text, `reasoning_content`) and the tool message
(`Wall time: 0.012 seconds\n<output>`). Every other key is unchanged between requests; nothing is moved or re-rendered
in earlier messages (append-only, unlike Qwen Code).

## 5. Headers

`User-Agent: kimi-code-cli/2.2.0`, the OpenAI SDK 6.34.0 `x-stainless-*` set (`package-version: 6.34.0`,
`retry-count: 0`, …), `accept`, `content-type`, `authorization: Bearer <key>`. Telemetry headers are off with
`KIMI_DISABLE_TELEMETRY=true` (Harbor sets it).

## 6. Stream reader, retries, stops

- Streamed tool calls are assembled per `index`; a chunk without index and with a name starts a call (id or a UUID),
  argument fragments are concatenated as text. `finish_reason` maps `stop`→completed, `tool_calls`→tool_calls,
  `length`→truncated, `content_filter`→filtered.
- **Retries:** up to 10 attempts per step (`DEFAULT_MAX_RETRY_ATTEMPTS`), delay `0.5 s × 2^n` capped at 32 s, with
  jitter, for 408/409/429/500/502/503/504/529 and network errors; a 404 ends the run at once ("failed to run prompt",
  seen offline). No headers timeout unless `KIMI_CODE_LLM_HEADERS_TIMEOUT_MS` (undici's default applies). The board
  saw delays 0.6/1.1/2.3 s and re-sends after ~365 s stalls.
- **Length stop:** the board saw the identical request re-sent after a `length` stop (23 of 26 on Ripple); the loop
  records `truncated` and continues. Not traced line by line.
- **Context overflow** (provider error): compaction and retry, up to 3 times (`compaction.md`).
