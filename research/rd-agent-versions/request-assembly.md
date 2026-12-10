# R&D-Agent 1.0.0: how a request is built

Path: `APIBackend.build_messages_and_create_chat_completion(user_prompt, system_prompt, json_mode=, json_target_type=)`
→ `_try_create_chat_completion_or_embedding` (R&D-Agent's retry loop) → `_create_chat_completion_auto_continue`
(continuation, parsing) → `LiteLLMAPIBackend._create_chat_completion_inner_function` → `litellm.completion(...,
stream=True)` → LiteLLM 1.102.1's OpenAI handler → the OpenAI Python SDK 2.54.0's sync client (httpx 0.28.1).

## Chat body

```json
{"messages":[{"role":"system","content":SYSTEM},{"role":"user","content":USER}],"model":"z-ai/glm-5.3-flash","reasoning_effort":"high","stream":true,"temperature":0.5}
```

- Compact JSON, raw UTF-8 (`example-request-1.0.0.json`, shortened).
- `messages`: `_build_messages` = [system (the default "You are an AI assistant who helps to answer user's questions."
  when None), the last 10 former messages, user]. Every data-science call passes no former messages, so a request
  is [system, user]; ChatSession (with history) is used only by the runner's debugging step, off at
  `DS_RUNNER_MAX_LOOP=1`.
- `model`: `CHAT_MODEL` without LiteLLM's `openai/` route prefix.
- `reasoning_effort`, `temperature` (`chat_temperature` 0.5): from LLM_SETTINGS. `max_tokens` is None and left out.
  `stream: true` (`chat_stream`). No `seed`, no `stream_options`.
- `response_format`: json_mode calls ask for `{"type": "json_object"}`, but the LiteLLM backend passes it only when
  `litellm.supports_response_schema(model)` is true; the model map doesn't know `z-ai/glm-5.3-flash`, so it is
  dropped (no recorded request carries one).

## Continuations, JSON hint, retries

- **Continuation** (`_create_chat_completion_auto_continue`): when the stream ends with `finish_reason` `length`,
  the reply so far is appended as an assistant message and the same request goes out again, up to 6 parts
  ("Failed to continue the conversation after 6 retries." raises, a failed try). The parts are concatenated.
- **Parsing**: json_mode or a target type → `JSONParser.parse` (direct, a ```json block, Python booleans fixed,
  both). Its failure message, when the hint isn't on yet, contains "'messages' must contain the word 'json' in some
  form": the retry loop then sets `add_json_in_prompt`, and every later try appends "\nPlease respond in json format."
  to each message from the last back to the system one. A target type → pydantic `TypeAdapter(target).validate_json`.
- **Tries** (`_try_create_chat_completion_or_embedding`): any exception (HTTP, parse, validation, continuation) → sleep
  `retry_wait_seconds` (1) → the whole call again from a fresh copy of the messages, 10 tries (`max_retry`), then
  "Failed to create chat completion after 10 retries." (RuntimeError).
- Above that, callers retry on their own: `build_cls_from_json_with_retry` (5 attempts, each appending "\n\nAttempt
  i: The previous attempt didn't work due to: <error>" to the user prompt; then FormatError), `wait_retry` on
  hypothesis generation (11 tries), the pipeline coder (5 tries while the code equals the current `main.py`, appending
  "\nPlease avoid generating same code to former code!").

## Embeddings

`create_embedding(texts)` → the same retry loop → `litellm.embedding(model=EMBEDDING_MODEL, input=[...])`:
`{"model":"openai/text-embedding-3-small","input":[...]}` (the `openai/` route prefix dropped once). One request per
call; inputs are whole texts (no batching below `embedding_max_str_num` 50). Used by CoSTEER's knowledge base:
embedding each new graph node, semantic search by content, and the similarity of a task to the solved ones
(`calculate_embedding_distance_between_str_list`: one request for source + target, normalised dot products).

## Headers and resends

`example-headers-1.0.0.json`. Chat: `x-stainless-retry-count: 0`, `x-stainless-read-timeout: 600.0`; LiteLLM gives the
SDK `max_retries=0` for these calls, so the SDK never resends a chat request (R&D-Agent's own loop does, as a new
request). Embeddings go through LiteLLM's default client (`max_retries` 2: the SDK may resend on 408/409/429/5xx or a
dropped connection; `read-timeout` "600").

## Streaming

The answer is an SSE stream; the backend concatenates each chunk's `delta.content` and keeps the last non-null
`finish_reason` (LiteLLM's mapping). Reasoning (`delta.reasoning`, `reasoning_details`) streams too and is ignored:
it reaches no later request. GLM spends output on reasoning; with no `max_tokens` the server's limit applies, and a
cut reply is continued as above.
