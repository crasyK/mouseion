# Mistral Vibe 3.1.5: the request

Path: the Core plans a completion Action from its context → the app server's runtime (`mistralai_vibe_local_harness/
vibe/_completion.py`) → `adapters/generic/_execute.py` (retries, stream guard) → `OpenAIAdapter.prepare_request`
(`adapters/generic/_openai_chat.py`, `_base.py`) → `httpx2.AsyncClient`. All observed in requests captured from the
real program (`drivers/`, README).

## 1. One streamed request per model call

`POST <api_base>/chat/completions`. One per model call (each step of a turn), plus compaction requests
(`compaction.md`) and retries (§6). Nothing else goes to the endpoint (`side-calls.md`).

## 2. The body

```text
{"model": "kit.glm-5.3-flash", "messages": [...], "temperature": 0.2, "reasoning_effort": "high", "tools": [...10...], "stream": true, "stream_options": {"include_usage": true}}
```

- **Written by `json.dumps(payload, ensure_ascii=False)`**: Python's default separators, **`", "` and `": "`**, so the
  body has a space after every comma and colon (neither compact like the OpenAI SDK's nor sorted); non-ASCII as is;
  no trailing newline.
- Key order fixed by `build_chat_payload`: `model, messages, temperature, [top_p], reasoning_effort, tools,
  [tool_choice], [max_tokens], stream, stream_options`. No `top_p` (unset), no `tool_choice`, **no `max_tokens`**
  (`agent_max_output_tokens` 0 and the format doesn't require one), no `parallel_tool_calls`. `stream_options` gains
  `stream_tool_calls: true` only for a provider named `mistral`.
- `model`: the config's model `name`. `temperature`: the config's (0.2 from Harbor). `reasoning_effort`: the config's
  `thinking` level as the OpenAI-chat wire value (`high` → `"high"`; `off` → `"none"`).
- Tools: `tool.model_dump(exclude_none=True)`: `{"type": "function", "function": {"name", "description",
  "parameters"}}` in a fixed order (`tools-3.1.5.json`): `todo`, `unified_harness_scratchpad`,
  `search_tool_functions`, `run_typescript`, `wait`, `read_file`, `write_file`, `edit`, `bash`, `skill`. Schemas mix
  styles: pydantic-generated ones with `$defs`, `title`, `anyOf` null (`todo`, `unified_harness_scratchpad`) and
  hand-written ones with `additionalProperties: false`, `minimum`/`maximum`, `default`.
- **Headers:** `content-type: application/json`, `authorization: Bearer <key>`, `user-agent: Mistral-Vibe/3.1.5`,
  **`x-affinity: <session id>`** (the session's UUID, the same as its log directory's name, constant for the run),
  `accept: */*`, `accept-encoding: gzip, deflate, br`.

## 3. The messages

| Message | Shape (key order as sent) |
|---|---|
| system | `{"role": "system", "content": <prompt>}` (`prompt-assembly.md`) |
| user | `{"role": "user", "content": <task>}` |
| assistant | `{"role": "assistant", "content"?, "reasoning_content"?, "tool_calls"?: [{"id", "index", "function": {"name", "arguments"}, "type": "function"}]}` |
| tool | `{"role": "tool", "content": <result text>, "name": <tool name>, "tool_call_id": <id>}` (`tool-results.md`) |

The assistant message is `LLMMessage.model_dump(exclude_none=True)` of what the stream accumulated:

- `content`: the streamed text; **left out** when there was none (not `null`, not `""`).
- **`reasoning_content`: the streamed reasoning, sent back on every earlier assistant turn.** The adapter reads the
  provider's reasoning field named by the provider config (`reasoning_field_name`, default `reasoning_content`).
  KIT streams `reasoning_content` (all 447 streamed replies in Mouseion's recordings), so it goes back. A stream
  using vLLM's newer `reasoning` key is ignored and nothing goes back (checked).
- `tool_calls`: accumulated from the deltas: `id`, `index` (the stream's), `function.name`, `function.arguments` **as
  the model streamed them** (spaces and key order kept), `type`. **Unparseable arguments are replaced by `"{}"`** in
  the history (checked: `{"command": "ls"` came back as `"{}"`, with the parse error as the call's result). A call
  without a name makes the reply count as unusable (retried once, §6).
- Parallel calls are kept in one assistant message; each gets its own tool message, in call order.
- `thinking_blocks` only for model names containing `claude`.

The context is kept by the Core and grows until compaction (`compaction.md`). There is no cache marking, no message
merging, no reminders injected into earlier messages.

## 4. Streaming

SSE with `stream_options.include_usage`. The adapter parses each `data:` chunk's `choices[0].delta` (`role` defaults to
assistant), accumulates content, reasoning and tool-call deltas by `index`, takes the last `finish_reason`, and the
usage chunk (`prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`), which feeds the compaction
check. A stream guard waits up to `api_timeout` 720 s for the first output and `api_stream_idle_timeout` 300 s of
silence after it (a stall is retried once).

## 5. How a turn ends

A reply without tool calls ends the turn; programmatic mode then exits (code 0) and prints the answer. A reply cut at
the output cap (`finish_reason` `length`) is discarded and asked again with feedback up to `output_limit_retries`
(6) times, then the run ends with `length` (exit 3). A refusal ends it (`refusal`, exit 3). Model-API failure after
retries: exit 2.

## 6. Retries (`adapters/_retry.py`, `generic/_execute.py`)

Retryable failures (5xx, 429, connection errors, stalls, empty replies, replies whose calls all lack names) are retried
with backoff `0.5 × 1.5^(n−1)` s plus up to 1 s jitter, capped at 30 s per wait, or the provider's `Retry-After`; a new
attempt starts only while the run's retry budget (`api_retry_max_elapsed_time`, 300 s) allows. Caps: one retry for a
stall, two for an empty reply, one for nameless calls. **Every retry sends the same body** (checked: a 500 and a 429
gave three identical bodies, 1.3 s and 1.2 s apart).

## 7. Example

`example-request-3.1.5.json` (38,881 bytes, verbatim): request 8 of the `tools` scenario: the system prompt (scratch
paths in it), the task, a turn with text, reasoning and `bash`; two parallel calls (`read_file`, `bash`) with
reasoning and no content; an `edit`; a failing `ls`; an unknown tool `python`; a call with unparseable arguments sent
back as `"{}"`; `run_typescript` with its result `2`.
