# Cline CLI 3.0.75: request assembly

Source: tag `cli-v3.0.75`: `sdk/packages/agents/src/agent-runtime.ts` (loop, request, reply assembly),
`sdk/packages/llms/src/providers/ai-sdk.ts` (`toAiSdkMessages`, `buildAiSdkStreamConfig`, tools, repair, retries),
`sdk/packages/shared/src/llms/ai-sdk-format.ts` (`formatMessagesForAiSdk`, `toAiSdkToolResultOutput`),
`llms/src/providers/builtins.ts` (provider specs, protocol inference), and `@ai-sdk/openai-compatible` 3.0.67
(`getArgs`, `doStream`, `convertToOpenAICompatibleChatMessages`). Checked: the binary's first request; the gateway
driver's first request (identical bytes) and its history request (`example-request-3.0.75.json`).

## 1. Route

Provider `openai-compatible` (family `openai-compatible` → protocol `openai-chat`, client `openai-compatible`) →
`@ai-sdk/openai-compatible` → `POST <baseUrl>/chat/completions`, streamed. The base URL comes from
`~/.cline/data/settings/providers.json` (written by `cline auth -b`). No model listing, no probe, nothing else to the
base URL before or after (checked).

Provider `openai` (what Harbor passes) is family `openai` → **Responses API** via `@ai-sdk/openai` at
`https://api.openai.com/v1` unless a base URL is set; not usable with KIT (`harbor.md`).

## 2. Body: keys and order

Compact `JSON.stringify` (no spaces, non-ASCII as is):

```json
{"model":"kit.glm-5.3-flash","reasoning_effort":"high","messages":[…],"tools":[…],"tool_choice":"auto","stream":true,"stream_options":{"include_usage":true}}
```

Full order of `getArgs`: `model`, `user`, `max_tokens`, `temperature`, `top_p`, `frequency_penalty`,
`presence_penalty`, `response_format`, `stop`, `seed`, provider-option extras, `reasoning_effort`, `verbosity`,
`messages`, `tools`, `tool_choice`, then `stream`, `stream_options`; undefined keys vanish.

| Key | Rule |
|---|---|
| `max_tokens` | absent: the CLI sets no output limit for an unknown model (fallback model info: 128,000-token window, no `maxTokens`) |
| `temperature` | absent (no request temperature) |
| `reasoning_effort` | from `--thinking <none\|low\|medium\|high\|xhigh>` → `reasoning: {enabled, effort}` → `"high"`; `none` or no flag → absent |
| `tools` | `[{type:"function", function:{name, description, parameters}}]` from the four yolo tools, in preset order (`tools-3.0.75.json`); `strict` not sent |
| `tool_choice` | `"auto"` whenever tools are present |

## 3. Messages

| Message | Shape (key order) |
|---|---|
| system | `{"role":"system","content":"<string>"}` |
| user | `{"role":"user","content":"<string>"}` for one text part; a parts array (`{"type":"text","text":…}`, images, files) otherwise |
| assistant | `{"role":"assistant","content":<text>,"reasoning_content":"<reasoning>","tool_calls":[…]}`: text parts concatenated; `content` is `null` when there are tool calls and no text, else the text (`""` possible); `reasoning_content` only when non-empty; `tool_calls` only when present |
| tool call | `{"id":"<provider id>","type":"function","function":{"name":…,"arguments":"<JSON.stringify(input)>"}}` |
| tool | `{"role":"tool","tool_call_id":"<id>","content":"<string>"}`: one message per result, in call order (§5) |

- **Reasoning replay:** every earlier assistant turn's reasoning goes back as `reasoning_content` (the stream's
  `reasoning_content`/`reasoning` deltas, concatenated); dropped only for Cerebras. A turn whose reasoning was dropped
  and that is otherwise empty is omitted.
- **Argument text:** the stream's argument fragments are assembled and parsed; the history keeps the parsed `input`
  and sends `JSON.stringify(input)`: compact, parse order (integer-like keys first). Unparseable text is first run
  through the AI SDK repair hook (`repairMalformedToolCall`: JSON repair strategies, then `JSON.stringify(repaired)`);
  if that fails the call carries `inputParseError` metadata and is answered with an error result (not traced byte for
  byte).
- **Call ids:** the provider's ids, kept.
- **Images:** for models without image input, image blocks become a placeholder text.
- Empty user/assistant content becomes a placeholder text part (`EMPTY_CONTENT_TEXT`).

## 4. One request in a run (example)

`example-request-3.0.75.json`: `first_request` (the binary, 14,439 bytes with `/app`), `first_request_agents_md`,
`first_request_gateway_driver` (identical to the binary's), `history_request` (15,844 bytes). The history request's tail:

```json
{"role":"assistant","content":"Let me inspect /app.","reasoning_content":"I should look at the directory first.","tool_calls":[{"id":"call_7f3a91","type":"function","function":{"name":"run_commands","arguments":"{\"commands\":[\"ls -la /app\",\"cat /app/notes.txt\"]}"}},{"id":"call_2b8c44","type":"function","function":{"name":"read_files","arguments":"{\"files\":[{\"path\":\"/app/regex.txt\",\"start_line\":null,\"end_line\":null}]}"}}]},
{"role":"tool","tool_call_id":"call_7f3a91","content":"[{\"query\":\"ls -la /app\",\"result\":\"total 8\\n…\",\"success\":true},{\"query\":\"cat /app/notes.txt\",\"result\":\"cat: /app/notes.txt: No such file or directory\\n\",\"error\":\"Command exited with code 1\",\"success\":false}]"},
{"role":"tool","tool_call_id":"call_2b8c44","content":"[{\"query\":\"/app/regex.txt\",\"result\":\"\",\"error\":\"Error reading file: ENOENT: …\",\"success\":false}]"},
{"role":"assistant","content":"Writing the regex now.","reasoning_content":"Nothing there yet; write the file."},
{"role":"user","content":"[SYSTEM] This run is not complete until you call one of these terminal completion tools: submit_and_exit. …"}
```

## 5. Tool results on the wire

`toAiSdkToolResultOutput`: a string result → `{type:"text"}` → the string; an object or array → `{type:"json"}` →
`JSON.stringify(value)` (compact, the executor's key order); an error result (`isError`) → `error-text` /
`error-json` likewise. So `run_commands` and `read_files` (arrays of records) and `editor` (one record) go back as JSON
text (`tool-results.md`).

## 6. Headers

```text
POST /r/TRIAL/v1/chat/completions HTTP/1.1
Authorization: Bearer <key>
Content-Type: application/json
User-Agent: ai-sdk-openai-compatible/3.0.67 ai-sdk-provider-utils/5.0.58 bun/1.4.2
Connection: keep-alive
Accept: */*
Host: …
Accept-Encoding: gzip, deflate, br, zstd
Content-Length: …
```

No Cline-specific headers for `openai-compatible` (the `cline` provider adds client headers and sticky sessions).

## 7. Streaming reader and per-reply handling

- `@ai-sdk/openai-compatible`'s SSE parser: `reasoning_content` (or `reasoning`) deltas → reasoning, `content` → text,
  `tool_calls` deltas accumulated by index; a stream without a finish reason → error "Response stream ended without a
  finish reason."
- The agent runtime builds the assistant message from the events: reasoning, text and tool-call parts.
  Finish `length` without tool calls → max-tokens recovery (nudge user message, up to 3 times); empty content with
  `stop` → "Model returned empty response" (retried as a transient failure by the empty-response middleware first).
- **Retries:** AI SDK `maxRetries: 3` at request start (`MODEL_REQUEST_MAX_RETRIES`), plus the empty-response retry
  middleware; then the runtime's transient-failure retry. Each failed run step counts toward the mistake tracker:
  **3 consecutive mistakes stop a yolo run** (`CLI_DEFAULT_MAX_CONSECUTIVE_MISTAKES`; Harbor's
  `max_consecutive_mistakes` kwarg would pass `--retries`).
- **Loop guard:** 3 identical consecutive tool calls → a user message `Detected 3 consecutive identical calls to
  \`<tool>\`; consider trying a different approach.`; 5 → the run stops.
- **No step cap** otherwise (`maxIterations` unset); `-t <seconds>` (Harbor's `timeout` kwarg) would cap the run.
