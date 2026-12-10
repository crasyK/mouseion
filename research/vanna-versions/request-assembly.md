# Vanna 2.0.2: the request

`OpenAILlmService` (`integrations/openai/llm.py`) with `AgentConfig()`: `stream_responses=True`, so every request is
`chat.completions.create(**_build_payload(request), stream=True)` through the OpenAI SDK 2.16.0 (`max_retries` 2,
timeout 600 s) and httpx 0.28.1.

## Body (`example-request-2.0.2.json`, from the static check's s3-memory scenario)

`{"messages", "model", "stream": true, "tool_choice": "auto", "tools"}`, the SDK's parameter order, compact JSON with
non-ASCII kept (httpx). Not sent: `temperature` (AgentConfig's 0.7 goes into the LlmRequest, which `_build_payload`
never reads), `max_tokens` (None), any reasoning effort, `stream_options` (so no usage is asked for; OpenRouter sends
it anyway), `parallel_tool_calls`.

Messages (`_build_payload`, from `Agent._build_llm_request`'s LlmMessages):
- `{"role": "system", "content": <prompt>}` first;
- the user's question `{"role": "user", "content": …}` (a new conversation per question; no earlier questions);
- a reply with calls: `{"role": "assistant", "content": <text or "">, "tool_calls": [{"id", "type": "function",
  "function": {"name", "arguments": json.dumps(arguments)}}]}`. `arguments` is the dict Vanna read from the model's
  text (below), dumped with Python's defaults: `", "` and `": "`, non-ASCII as `\uXXXX`, members in the model's
  order (Fausth's `python_dumps`). A reply without calls ends the question and never goes back;
- each result `{"role": "tool", "content": …, "tool_call_id": …}`, in the order of the calls, after the assistant
  message.

Tools: `[{"type": "function", "function": {"name", "description", "parameters"}}]`, `parameters` the argument model's
`model_json_schema()` (`tools-2.0.2.json`). `tool_choice` is `"auto"` whenever tools are sent (always here).

Headers: the SDK's (`User-Agent: OpenAI/Python 2.16.0`, the `X-Stainless-*` set, `x-stainless-retry-count`,
`x-stainless-read-timeout: 600`); `Authorization: Bearer <key>` (the placeholder in the sandbox; the forwarder puts the
proxy key in).

## Reading the stream (`stream_request`, then `Agent._handle_streaming_response`)

- Chunks without `choices` are skipped; `[DONE]` ends; a chunk with `error` makes the SDK raise `APIError`.
- `delta.content`: each non-empty piece appended. **Nothing else of the delta is read**: `reasoning`,
  `reasoning_details` (OpenRouter streams both for GLM 5.3 Flash) and `reasoning_content` are dropped, so no
  reasoning ever goes back to the model. (Nod's and pine's copies sent `reasoning_details` back; Vanna doesn't.)
- `delta.tool_calls`: by `index` (or 0); an `id` or a `name` that arrives overwrites the last one; argument pieces are
  joined. At the end, every builder with a name becomes a call (`id` or `"tool_call"`), arguments
  `json.loads(text or "{}")`: an object as it is, any other JSON value as `{"args": value}`, a text that isn't JSON as
  `{"_raw": text}`. A call without a name is dropped.
- The reply is a tool call when it has calls; its text is the joined content (None when empty: the assistant message
  then carries `""`).

## The loop

`while tool_iterations < max_tool_iterations (10)`: request; a reply with calls → `tool_iterations += 1`, the
assistant message, each call through `ToolRegistry.execute` in order, each result as a tool message, then the next
request; a reply without calls → the text is the answer, the question ends. After the tenth round of calls the loop
ends without another request (a "Tool limit reached" message for the UI only).

## Retries and failures

The SDK sends a request again (at most twice, 0.5–8 s back-off) after a connection error, 408, 409, 429 or ≥ 500
(unless `x-should-retry` says otherwise); never once a stream has begun. Any exception that reaches
`Agent.send_message` (a 4xx, a third failure, a broken stream) is caught there: an error card for the UI, and the
question ends. Nothing else is sent.
