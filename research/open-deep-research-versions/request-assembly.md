# Request assembly

Every request is `POST $OPENAI_BASE_URL/chat/completions` by `AsyncOpenAI` (openai 2.32.0) through langchain-openai
1.1.14's `ChatOpenAI._agenerate` → `client.with_raw_response.create(**payload)` (or `beta…parse` for structured
output). Observed byte for byte in the static check (`checks/odr_side.py` records what httpx sends).

## The body

Key order: `messages`, `model`, `max_completion_tokens`, [`response_format`], `stream`, [`tools`].

- **`max_completion_tokens`**, not `max_tokens`: langchain-openai renames `max_tokens` for every model in
  `_get_request_payload` (1.1.x). Values per stage: 10000, compression 8192.
- **`stream: false`** always (no `stream_options`: `stream_usage` stays off with `OPENAI_BASE_URL` set).
- No `temperature`, `n`, `tool_choice`, `parallel_tool_calls` or `user`.
- **Serialisation:** the SDK's `json.dumps(..., ensure_ascii=False, separators=(",", ":"))` (openai 2.x
  `_build_request`: compact, UTF-8 raw). `wire.dumps`.

Messages (`_convert_message_to_dict`):

| Message | Keys, in order |
|---|---|
| system | `content`, `role: system` |
| user | `content`, `role: user` |
| assistant | `content`, `role: assistant`, [`tool_calls`]; `content` is **null** when it is "" and there are calls |
| tool | `content`, `role: tool`, `tool_call_id` (the tool message's `name` isn't sent) |

- A tool call is `{"type":"function","id":…,"function":{"name":…,"arguments":…}}` (`type` first). `arguments` is
  **`json.dumps(args, ensure_ascii=False)`** of the parsed arguments (langchain-openai re-serialises
  `tool_call["args"]`), with the default separators (`", "`, `": "`): the model's own argument text is not sent back.
- **Reasoning isn't sent back.** KIT's GLM returns `reasoning_content`; langchain-openai keeps it out of the
  `AIMessage` content and never writes it into a request.
- Tool message content is a string, or a **list of content blocks** for MCP results (`tool-results.md`).
- Invalid tool calls (arguments that aren't a JSON object) become `invalid_tool_calls`: the message is sent back
  with them as calls whose `arguments` are the raw text, and the graph sees no calls (not covered: gap 23).

## Tools

`bind_tools` → `convert_to_openai_tool`: `{"type":"function","function":{"name","description","parameters"}}`.
Pydantic models (`ConductResearch`, `ResearchComplete`) give their docstring as the description and JSON Schema
parameters without `title` keys; `think_tool` comes from its `@tool(description=…)` and signature; the MCP `search`
tool from the server's `tools/list` `inputSchema` (`langchain_mcp_adapters.tools.convert_mcp_tool_to_langchain_tool`).
All as sent: `tools-1b7d2e8.json`.

## Structured output (brief, clarify)

`with_structured_output(ResearchQuestion)` with langchain-openai 1.1's default method `json_schema`: the request
carries

```
"response_format":{"type":"json_schema","json_schema":{"schema":{…,"additionalProperties":false},"name":"ResearchQuestion","strict":true}}
```

(`schema` before `name` and `strict`; `additionalProperties: false` added for strict mode), no tools, and goes
through `client.beta.chat.completions.parse`, so the request also carries the header
`x-stainless-helper-method: chat.completions.parse`. The answer's content is parsed as JSON into the model; a
parse error raises and `with_retry` sends the same request again (3 attempts in all). **Risk for the recording:** if
KIT refuses `response_format` with a `json_schema`, the brief fails three times and ODR dies before the supervisor
(NOTES.md, For the user).

## Headers

`example-headers-1b7d2e8.json`. Every request: `accept: application/json`, `content-type`, `user-agent:
AsyncOpenAI/Python 2.32.0`, the `x-stainless-*` set (`lang`, `package-version 2.32.0`, `os`, `arch`, `runtime
CPython`, `runtime-version` = the container's Python, 3.11.15; `async: async:asyncio`), `x-stainless-raw-response:
true` (langchain-openai reads raw responses), `x-stainless-retry-count` (0, then 1 and 2 on the SDK's retries),
`authorization: Bearer <key>`. The copy compares bodies; headers are listed here, not replayed (as for every entry).

## Retries per stage

| Layer | Where | What it re-sends |
|---|---|---|
| OpenAI SDK `max_retries` 2 | every request | the same bytes, `x-stainless-retry-count` +1, on no answer, 408, 409, 429, 5xx |
| `with_retry(stop_after_attempt=3)` | clarify, brief, supervisor, researcher | the same body after the SDK gives up or the structured output fails to parse (retry-count back to 0) |
| compression loop | `compress_research` | 3 attempts; after a token-limit error a trimmed history (`compaction.md`) |
| report loop | `final_report_generation` | token-limit errors only, by truncating the findings; none for the kit model |

So one supervisor or researcher request can be sent up to 9 times before its exception ends the research phase.
