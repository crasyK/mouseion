# AIDE ML 0.2.2: request assembly

Path in the run: `aide.backend.query` → `determine_provider` ("openai" for `kit.glm-5.3-flash` because
`OPENAI_BASE_URL` is set) → `backend_openai.query` → `use_chat_api` (base URL set, name not `gpt-`/`o<n>-`/
`codex-mini-latest`) → `backoff_create(_custom_client.chat.completions.create, …)`.
`_custom_client = openai.OpenAI(api_key=$OPENAI_API_KEY, base_url=$OPENAI_BASE_URL, max_retries=0)`, created once.

## Body

`POST {OPENAI_BASE_URL}/chat/completions`, the OpenAI SDK 2.7.1's JSON (`json.dumps(…, ensure_ascii=False,
separators=(",", ":"))`, keys in the order of the `create()` call's keyword arguments, `NOT_GIVEN` left out):

| Key | Value |
|---|---|
| `messages` | `[{"role": "system", "content": <the compiled text>}]`, always exactly one |
| `model` | `agent.code.model` for code requests, `agent.feedback.model` for reviews (both `kit.glm-5.3-flash` in the run) |
| `temperature` | `agent.code.temp` / `agent.feedback.temp`, 0.5 each (a float: `0.5`) |
| `tool_choice` | review only: `{"type":"function","function":{"name":"submit_review"}}` |
| `tools` | review only: `[{"type":"function","function":{"name":"submit_review","description":…,"parameters":…}}]` (`tools-0.2.2.json`) |

No `stream`, no `max_tokens` (AIDE renames a `max_tokens` kwarg to `max_output_tokens`, but none is passed for
code or review), no reasoning parameter, no `n`, no `user`, no `stream_options`. Examples:
`example-request-0.2.2.json` (a draft), `example-review-request-0.2.2.json`. Non-ASCII characters (from a script's
output) are sent as UTF-8, unescaped.

## Headers (`example-headers-0.2.2.json`, key masked)

`accept: application/json`, `content-type: application/json`, `user-agent: OpenAI/Python 2.7.1`, the SDK's
`x-stainless-*` set (lang, package version, OS `Linux`, arch, runtime `CPython`, **runtime version = the container's
Python**, async false, `retry-count: 0` always since the SDK doesn't retry, `read-timeout: 600`), `authorization:
Bearer <OPENAI_API_KEY>`. httpx 0.28.1 adds host, accept-encoding, connection, content-length. No idempotency key
(`max_retries=0`). The rebuild matches bodies; the headers are recorded but not part of the verdicts (as for the other
entries).

## The answer

Not streamed: one JSON. AIDE reads `choices[0].message` and `usage.prompt_tokens` / `completion_tokens` (an answer
without `usage` raises `AttributeError` and kills the run; the copy's `wire.message` does the same):

- code request: `message.content` (a string; `None` kills the run in `extract_code`);
- review: `message.tool_calls[0]` if any (`tree-search.md`, "The review reply"). Other calls, reasoning fields and
  `finish_reason` are ignored. Nothing is sent back: the next request is built from the journal only.

## The rebuild (harnesses/aide/0.2.2/wire.py)

`body(request, cfg)` turns the engine's request (system only, after `replace_context`) into the bytes above: the
system text as the one message, the model and temperature from the host's `WireConfig`, and for the review the tool
in AIDE's form with the named `tool_choice` (the engine says `required`, gap 3). `dumps` is AIDE's SDK's
serialisation. The replay compares every request byte for byte.
