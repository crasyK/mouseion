# GPT-Researcher 3.8.0: how a request is made

Every model call goes `create_chat_completion` (`utils/llm.py`) → `GenericLLMProvider` (`llm_provider/generic/base.py`,
`openai` provider: `langchain_openai.ChatOpenAI(model, temperature, max_tokens, **llm_kwargs)`, base URL and key from
`OPENAI_BASE_URL`, `OPENAI_API_KEY`) → `ainvoke` (`stream: false`) or `astream` (`stream: true`) → `AsyncOpenAI`
3.66.0 → `POST <base>/chat/completions` over httpx2.

## Body

Compact JSON (`separators=(",", ":")`), non-ASCII written raw, keys in this order:

| Key | agent | queries | report |
|---|---|---|---|
| `model` | `z-ai/glm-5.3-flash` | same | same |
| `stream` | `false` | `false` | `true` |
| `messages` | system, user | user | system, user |
| `max_completion_tokens` | 4000 | — | 12000 |
| `stream_options` | — | — | `{"include_usage": true}` |
| `temperature` | 0.15 | 0.4 | 0.35 |

Each message is `{"content": …, "role": …}` (content first: LangChain's conversion). langchain-openai sends
`max_tokens` as `max_completion_tokens`. **No** `reasoning_effort`: GPT-Researcher adds it only for models in
`SUPPORT_REASONING_EFFORT_MODELS` (OpenAI's o-series and GPT-5 names), and passes `LLM_KWARGS` otherwise
(not set). No tools, no response format, no `n`, no `top_p`.

Examples: `example-request-3.8.0-{agent,queries,report}.json` (the static check's `main` scenario).

## Headers

`example-headers-3.8.0.json`: the SDK's `x-stainless-*` set (`x-stainless-async: async:asyncio`,
`x-stainless-retry-count` counts the SDK's own re-sends), `user-agent: AsyncOpenAI/Python 3.66.0`. The non-streamed
calls (agent, queries) carry `x-stainless-raw-response: true` (langchain-openai reads the raw response for headers);
the streamed report doesn't. The rebuild predicts the headers per stage (`wire.headers`) and checks them in replay.

## Answers

Non-streamed: `choices[0].message.content`. Streamed: the deltas' `content` joined (OpenRouter's SSE also carries
`reasoning` and `reasoning_details` deltas and a `: OPENROUTER PROCESSING` comment line; GPT-Researcher ignores
the reasoning). Nothing of an answer is sent back to the model except what the next prompt quotes (the role prompt
as the report's system message; the sub-queries only as searches).
