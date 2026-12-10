# DB-GPT 0.8.3: the requests

## Per round

`ConversableAgent.generate_reply` loops up to `max_retry_count` (60) rounds within `max_timeout` (900 s). Each round
`_load_thinking_messages` builds the messages afresh:

1. the system prompt (prompt-assembly.md);
2. the earlier turns of the conversation (`historical_dialogues`: each earlier question as `human`, its stored final
   answer, the `final_content` of the view message, as `ai`);
3. the memory's messages (`read_memories`, memory.md), at most five fragments;
4. the ContextManager pass (compaction.md: the normal state leaves them as they are);
5. the user prompt `Question: {{ question }}` (`_REACT_USER_TEMPLATE`, jinja2).

`_thinking_native` maps the roles (human → user, ai → assistant) and sends them with the native tools
(`_build_openai_tools`: every ToolPack tool, its `parameters_schema()` with `intention` and `thought` added as optional
string properties). The first request of a question is `[system, user "Question: …"]`.

## The body

`OpenAILLMClient._build_request` → `client.chat.completions.create(messages=…, **payload)`; the SDK writes
`{"messages", "model", "max_tokens", "stream", "temperature", "tool_choice", "tools"}` compactly with non-ASCII as is:

- `model`: the configured model name (`z-ai/glm-5.3-flash`);
- `max_tokens`: 16384 (`_agentic_max_new_tokens = max(8000, 16384)`); GLM spends part of it on reasoning, kept as is;
- `stream`: true; `temperature`: 0.6 (the UI's); `tool_choice`: `"auto"` (`"required"` only for the report author);
- no `reasoning_effort`, no `stream_options`, no `parallel_tool_calls`.

## The answer

`generate_stream_v1`: `content` deltas joined (None skipped); `reasoning_content` read only where a delta has that
attribute (OpenRouter streams `reasoning` and `reasoning_details`, which DB-GPT never reads, so nothing of GLM's
reasoning reaches it or goes back); `tool_calls` merged by index (id and name overwrite when present, argument pieces
appended, missing indexes filled with empty calls). A stream with no text, no reasoning content and no calls yields
no output: "LLM generate stream is null!", an `LLMChatError`; `_thinking_native` waits 10 s and sends the same request
again, three tries in all, then the turn fails (`ValueError`). The SDK itself sends again up to twice on no answer,
408, 409, 429, ≥ 500.

## Retries in the copy

`run.py` (Session.final): the SDK's two resends per create call, then `_thinking_native`'s three tries; a request sent
again is compared with the same body and logged as an attempt.
