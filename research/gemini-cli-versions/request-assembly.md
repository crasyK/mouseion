# Gemini CLI 0.71.1: request assembly and the generateContent wire

Source: tag `v0.71.1`, `packages/core/src/core/geminiChat.ts` (history, request contents, stream reader, retries),
`core/client.ts` (turn loop), `core/contentGenerator.ts` (SDK client, headers, base URL), `services/modelConfigService.ts`
and `config/defaultModelConfigs.ts` (generation config), and the bundled `@google/genai` 1.30.0 converters
(`generateContentParametersToMldev`, `contentToMldev$1`, `partToMldev$1`, `functionCallToMldev$1`,
`generateContentConfigToMldev`, in `chunk-4UW3VJTT.js`). Bytes checked by running the shipped bundle offline
(README §Method; `example-request-0.71.1.json`).

This file is also the specification the recording proxy needs for its generateContent ↔ Chat Completions translation
(`docs/plan-automation.md` §3 step 7): §1–4 are what arrives at the proxy, §6 is what the CLI expects back, §7 is a
checklist.

## 1. Route and URL

Auth type `gemini-api-key` (Harbor pins it in `settings.json`) selects the `GoogleGenAI` SDK with `vertexai: false`,
`httpOptions.baseUrl = $GOOGLE_GEMINI_BASE_URL` (validated only with `new URL`; `http://` is fine) and the API key.

| Request | Method and path (appended to the base URL) |
|---|---|
| main loop (streamed) | `POST /v1beta/models/<model>:streamGenerateContent?alt=sse` |
| side requests (`generateContent`, `generateJson`) | `POST /v1beta/models/<model>:generateContent` |
| token count (only for image/PDF parts) | `POST /v1beta/models/<model>:countTokens` |

- `<model>` is the **resolved** model, not the alias: Harbor's `--model=runtime-kit.glm-5.3-flash-high` resolves through
  `modelConfigs.customAliases` to `kit.glm-5.3-flash`. Side requests carry their own model names (`side-calls.md`).
- `v1beta` comes from the SDK default; `GOOGLE_GENAI_API_VERSION` would change it.
- With Harbor's base URL `http://192.0.2.1:8788/r/<trial>/v1` the path becomes
  **`/r/<trial>/v1/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse`**: the proxy must route this path
  (or our wrapper passes the base URL without `/v1`, see `harbor.md`).
- Nothing else goes to the base URL: no model listing, no probe, no `countTokens` for text-only requests (checked:
  the capture's only request to the stub was the model request).

## 2. Headers (captured, in order)

```text
POST /r/TRIAL/v1/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse HTTP/1.1
host: 127.0.0.1:47831
connection: keep-alive
User-Agent: GeminiCLI-tui/0.71.1/runtime-kit.glm-5.3-flash-high (linux; x64; terminal)
x-goog-api-client: google-genai-sdk/1.30.0 gl-node/v22.23.1
Content-Type: application/json
x-gemini-api-privileged-user-id: c4b7691e-0881-4c8a-8599-657be1b6decc
x-goog-api-key: <key>
accept: */*
accept-language: *
sec-fetch-mode: cors
accept-encoding: gzip, deflate
content-length: 49814
```

- `User-Agent`: `GeminiCLI-<clientName>/<version>/<model as given on the command line> (<platform>; <arch>; <surface>)`;
  headless still says `tui` and `terminal`. The **alias** name appears here.
- `x-gemini-api-privileged-user-id`: `~/.gemini/installation_id`, a random UUID made on first start; sent only while
  usage statistics are on (default). Per trial a new value.
- `x-goog-api-client` carries the Node version. `GEMINI_CLI_CUSTOM_HEADERS` would add headers;
  `GEMINI_API_KEY_AUTH_MECHANISM=bearer` would send `Authorization: Bearer` instead of `x-goog-api-key`.
- Side requests: the same set (UA with the run's `--model` string).

## 3. Body

Compact `JSON.stringify` of the SDK's converted request (no spaces, non-ASCII as is). Top-level key order:

```json
{"contents":[…],"systemInstruction":{"parts":[{"text":"…"}],"role":"user"},"tools":[{"functionDeclarations":[…]}],"generationConfig":{"thinkingConfig":{"includeThoughts":true,"thinkingLevel":"HIGH"}}}
```

`systemInstruction`, `tools`, `toolConfig`, `safetySettings`, `cachedContent` are written onto the top level while the
config is converted, so they land between `contents` and `generationConfig`. Neither `toolConfig` nor `safetySettings`
is set by Gemini CLI here.

**Content:** `{"parts":[…],"role":"user"|"model"}` (parts **before** role).

**Part key order** (the SDK's `partToMldev`, whatever the CLI's own order): `mediaResolution`, `codeExecutionResult`,
`executableCode`, `fileData`, `functionCall`, `functionResponse`, `inlineData`, `text`, `thought`,
`thoughtSignature`, `videoMetadata`. So a call with a signature is `{"functionCall":{…},"thoughtSignature":"…"}`.

- `functionCall`: `{"id":…,"args":{…},"name":…}` (`functionCallToMldev`: **id, args, name**; `partialArgs`/`willContinue`
  rejected). `args` is the object the CLI holds, serialised in its own key order.
- `functionResponse`: passed through as the CLI built it: `{"id":…,"name":…,"response":{"output":"…"}}` or
  `{"error":"…"}` instead of `output`; `parts` after `response` for multimodal results.
- `inlineData`: `{"data":…,"mimeType":…}`; `fileData`: `{"fileUri":…,"mimeType":…}`.

**tools:** one object `{"functionDeclarations":[…]}` with the declarations in registry order (`tools-0.71.1.json`), each
`{"name","description","parametersJsonSchema"}` (JSON Schema, not the OpenAPI `parameters` form), passed through
unchanged. 21,963 bytes pretty; 15 declarations.

**generationConfig** (key order of `generateContentConfigToMldev`): `temperature`, `topP`, `topK`, `candidateCount`,
`maxOutputTokens`, `stopSequences`, `responseLogprobs`, `logprobs`, `presencePenalty`, `frequencyPenalty`, `seed`,
`responseMimeType`, `responseSchema`, `responseJsonSchema`, `responseModalities`, `mediaResolution`, `speechConfig`,
`thinkingConfig`, `imageConfig`; each only when set. Values come from the model config service:

| Run | `generationConfig` |
|---|---|
| Harbor with `reasoning_effort=high` (alias `runtime-kit.glm-5.3-flash-high`, which extends nothing) | `{"thinkingConfig":{"includeThoughts":true,"thinkingLevel":"HIGH"}}` |
| `--model=kit.glm-5.3-flash`, no alias (unknown model → `chat-base`) | `{"temperature":1,"topP":0.95,"topK":64,"thinkingConfig":{"includeThoughts":true}}` |
| loop check (`loop-detection` → `base`) | `{"temperature":0,"topP":1,"responseMimeType":"application/json","responseJsonSchema":{…}}` |
| compression (`chat-compression-default` → resolved `gemini-3.1-pro-preview-customtools`, a `chat-base-3` alias) | `{"temperature":1,"topP":0.95,"topK":64,"thinkingConfig":{"includeThoughts":true,"thinkingLevel":"HIGH"}}` |

No `maxOutputTokens` is ever sent for the main loop (Gemini CLI assumes a 1,048,576-token window and 65,536 output for
known models, nothing for unknown ones). A retry after an invalid stream adds `isRetry` to the config key, which only
changes `chat-base` descendants (temperature 1, already 1).

## 4. Contents: history and how turns are written back

`contents` = the chat history, curated, then:

1. **Merged roles:** consecutive contents of the same role become one (`coalesceConsecutiveRoles`): session context +
   task → one user content with two parts; a user `functionResponse` turn followed by a nudge text → one content.
2. **Synthetic thought signatures:** for "modern" models (Gemini 3 **and every custom model id**,
   `supportsModernFeatures`), the first `functionCall` part of **every** model turn without a signature gets
   `"thoughtSignature":"skip_thought_signature_validator"` (`ensureActiveLoopHasThoughtSignatures`). Other calls in the
   same turn get none. A signature the reply carried on a part is kept.
3. **Id prefixes stripped:** the CLI stores call ids as `<toolName>__<id>` and strips the prefix on the wire
   (`stripToolCallIdPrefixes`); an empty `text` key next to other keys is removed.
4. **Terminal user turn:** if the last content is not a user turn with non-thought content, a user turn is appended:
   the missing function responses with `{"error":"Response was lost or interrupted."}`, or `Please continue.`
   (`ensureTerminalUserTurn`).

**Model turns** are stored from the stream (`processStreamResponse`): every non-thought, non-empty part in arrival
order, consecutive plain text parts concatenated, `functionCall` parts as they came (complete objects, the SDK gives no
partial arguments). **Thought parts (`thought: true`) are never stored**: reasoning is not sent back. A model turn with
only a function call has no text part.

**Tool results:** one user content holding a `functionResponse` part per call, in the order the scheduler returns the
completed calls (the request order); built by `convertToFunctionResponse` (`tool-results.md`).

**Call ids:** taken from the reply's `functionCall.id`. A reply without an id gets `call_<Date.now()>_<n>` written into
the history at the end of the stream (`geminiChat.ts` ~1920) and that string is sent back: **the proxy should always
supply an id**. `setHistory` (resume, compression) fills missing ids with `synth_<name>_<hash>`.

**Argument text:** there is none in Gemini's format; `args` is an object. The CLI keeps the object the SDK parsed from
the SSE JSON and re-serialises it with `JSON.stringify` inside the request: key order = the order in the reply JSON
(our proxy's), integer-like keys first. Fausth's `model_order` describes it if the proxy writes keys in the model's
order.

**Images:** `read_file` of an image yields `inlineData` parts; for models without multimodal function responses they go
as sibling parts, older ones are replaced by `[Binary content omitted from previous turn to conserve memory]`. A
binary injection (audio/video from `read_file`) adds a synthetic model turn `Binary content received. Proceeding with
analysis.` marked `thought: true` with the synthetic signature (not reached in Terminal-Bench text tasks).

## 5. Examples

`example-request-0.71.1.json`: `first_request` (49,274 bytes with Harbor paths), `second_request` (a model turn with text
+ `update_topic` + `run_shell_command` calls and both responses; the first call carries the synthetic signature, the
second none), `first_request_no_effort`, `compression_summary`, `compression_verify`, `after_compression`,
`loop_detection`. Request 2's tail, compact:

```json
{"parts":[{"text":"I'll start by looking at the working directory."},{"functionCall":{"id":"call_7f3a91","args":{"title":"Inspecting /app","summary":"Looking at the files before writing the regex."},"name":"update_topic"},"thoughtSignature":"skip_thought_signature_validator"},{"functionCall":{"id":"call_2b8c44","args":{"command":"ls -la /app","description":"List the task directory."},"name":"run_shell_command"}}],"role":"model"},{"parts":[{"functionResponse":{"id":"call_7f3a91","name":"update_topic","response":{"output":"Current topic: \"Inspecting /app\"\nTopic summary: Looking at the files before writing the regex."}}},{"functionResponse":{"id":"call_2b8c44","name":"run_shell_command","response":{"output":"<untrusted_context>\nOutput: total 8\n…\nProcess Group PGID: 4242\n</untrusted_context>"}}}],"role":"user"}
```

## 6. The response the CLI expects (what the proxy must send back)

**Streaming** (`streamGenerateContent?alt=sse`): HTTP 200, then SSE events, each matched by
`/^\s*data: (.*)(?:\n\n|\r\r|\r\n\r\n)/` (one JSON per `data:` line; no `event:` lines needed). A body chunk that parses
as JSON with an `error` member and a 4xx/5xx `code` raises an `ApiError` (retryable for 429/5xx). Each event is a
`GenerateContentResponse`:

```json
{"candidates":[{"content":{"parts":[{"text":"…","thought":true}],"role":"model"},"index":0}],"usageMetadata":{…},"modelVersion":"kit.glm-5.3-flash","responseId":"…"}
{"candidates":[{"content":{"parts":[{"text":"I'll look at the files."}],"role":"model"},"index":0}]}
{"candidates":[{"content":{"parts":[{"functionCall":{"id":"call_abc","name":"run_shell_command","args":{"command":"ls -la /app"}}}],"role":"model"},"finishReason":"STOP","index":0}],"usageMetadata":{"promptTokenCount":12000,"candidatesTokenCount":80,"totalTokenCount":12300,"thoughtsTokenCount":220}}
```

What the reader does with them (`processStreamResponse`):

- `thought: true` parts are shown and logged (`subject`/`description` parsed from `**Subject**` headings) but never
  stored; text parts are concatenated; `functionCall` parts are collected from `chunk.functionCalls` (the SDK getter:
  all `functionCall` parts of `candidates[0]`), so **each call must arrive complete, with `args` as an object**.
- A chunk is "valid" only with a candidate whose content has parts (a model content with zero parts is also valid);
  invalid chunks still count for `finishReason` and `usageMetadata`.
- `usageMetadata.promptTokenCount` becomes the chat's last prompt token count (compression threshold, truncation
  threshold `4 × (1,048,576 − count)` chars); missing usage leaves the estimate.
- **Validation after the stream** (no tool call in the turn): no `finishReason` → `NO_FINISH_REASON`;
  `MALFORMED_FUNCTION_CALL` / `UNEXPECTED_TOOL_CALL` → error; empty visible text with `MAX_TOKENS`, `SAFETY`,
  `RECITATION`, `OTHER` → error; empty text but thoughts → `THINKING_ONLY_RESPONSE`; nothing at all →
  `NO_RESPONSE_TEXT`. All are `InvalidStreamError`s and are **retried** (below), the last two with a nudge text.
  HTML comments and zero-width characters do not count as text.

**Non-streaming** (`generateContent`): one `GenerateContentResponse` JSON body; `generateJson` reads the text of the
first candidate and parses it as JSON (the loop check needs `unproductive_state_confidence`).

## 7. Translation checklist for the proxy (proposal; the choices are ours, recorded with the run)

| Gemini side (from the CLI) | Chat Completions side (to KIT) |
|---|---|
| model in the URL path | `model` |
| `systemInstruction.parts[*].text` | one `system` message |
| user content text parts | `user` message (join the parts or send a parts array: a proxy decision; the recording keeps the Gemini bytes either way) |
| user `functionResponse` parts | one `tool` message each, `tool_call_id` = `id`, `content` = `response.output` / `response.error` (or the JSON of `response`) |
| model content: text parts, `functionCall` parts (signature ignored) | `assistant` with `content` and `tool_calls[{id, type:function, function:{name, arguments: JSON.stringify(args)}}]` |
| `tools[0].functionDeclarations[*]` | `tools[{type:function, function:{name, description, parameters: parametersJsonSchema}}]` |
| `thinkingConfig.thinkingLevel` (`HIGH`) | `reasoning_effort` (`high`) |
| `temperature`, `topP`, `maxOutputTokens`; `topK` | `temperature`, `top_p`, `max_tokens`; drop `topK` |
| `responseMimeType: application/json` + `responseJsonSchema` | `response_format` (`json_schema` or `json_object`) |
| `:streamGenerateContent?alt=sse` | `stream: true`, `stream_options: {include_usage: true}` |

Back, per SSE event: `delta.reasoning_content` → `{"text":…, "thought":true}` parts; `delta.content` → `{"text":…}`;
`delta.tool_calls` buffered by index and emitted **complete** as `{"functionCall":{"id","name","args"}}` once the call
is finished (unparseable `arguments`: a proxy decision, e.g. `{}` plus a log line); `finish_reason` `stop`/`tool_calls`
→ `STOP`, `length` → `MAX_TOKENS`, `content_filter` → `SAFETY`, on the last event; `usage` → `usageMetadata`
(`prompt_tokens` → `promptTokenCount`, `completion_tokens` → `candidatesTokenCount`, `total_tokens`,
`completion_tokens_details.reasoning_tokens` → `thoughtsTokenCount`). Send response headers at once and stream: the CLI
gives up on a request whose headers take more than 60 s (§8).

## 8. Retries, timeouts, limits

- **Fetch timeouts:** undici global dispatcher with a 60 s headers timeout and a 300 s body (between chunks) timeout
  (`utils/fetch.ts`); `requestTimeoutMs` in settings would raise them. Observed offline: the held request was re-sent
  byte-identical 66 s after the first.
- **Connection-phase retries** (`retryWithBackoff`): up to 10 attempts, 5 s initial delay doubling to 30 s, with jitter,
  for 429, 5xx and network errors (`retryFetchErrors`); 4xx other than 429 are final. A persistent 429 on Google auth
  would trigger a model fallback; not with an API key and a custom model.
- **Mid-stream retries:** an `InvalidStreamError` or a retryable error inside the stream re-sends the request, up to 4
  attempts, 1 s exponential backoff. After `THINKING_ONLY_RESPONSE` the retry appends
  `[System: You previously generated thoughts but failed to provide a final user-facing response. Please ensure you
  provide your final answer or call a tool now.]`, after `NO_RESPONSE_TEXT`
  `[System: You previously returned an empty response with no text or thoughts. Please ensure you provide your final
  answer or call a tool now.]`, to the last user turn of the request only (`applyRetryNudge`; not stored).
- **Turn limits:** `model.maxSessionTurns` −1 (unlimited); 100 bounded turns per user message chain; local loop detection
  (5 identical tool calls in a row, or 10 repeats of a 50-char content chunk) and the LLM check (`side-calls.md`). A
  detected loop first injects `System: Potential loop detected. Details: …` as a user turn and continues; a second
  detection stops the run.
- **Context limit:** before each turn, if the estimated new request exceeds `1,048,576 − last prompt tokens`, the turn
  is not sent (never reached with GLM's real window; KIT would reject first, which the CLI treats as an API error).
