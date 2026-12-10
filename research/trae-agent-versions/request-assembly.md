# Trae Agent (e839e55): request assembly

Source: `trae_agent/utils/llm_clients/openai_client.py` (Responses), `openai_compatible_base.py` +
`openrouter_client.py` (Chat Completions), `retry_utils.py`, `trae_agent/agent/base_agent.py`, `config.py`; the
OpenAI Python SDK (1.86.0 from `uv.lock` unless said) and httpx 0.28.1. Bytes from captures t1–t4 and sdk-*
(`README.md`); `drivers/pyjson_check.py` reproduces all 22 captured bodies.

## 1. Routes

| Config provider | Client | Endpoint | Harbor model name |
|---|---|---|---|
| `openai` | `OpenAIClient` | `POST <base_url>/responses`, **non-streaming** | `openai/<model>` (also with `--api-format openai_chat_completions`: Harbor still writes provider `openai`) |
| `openrouter` | `OpenRouterClient` (`OpenAICompatibleClient`) | `POST <base_url>/chat/completions`, **non-streaming** | `openrouter/<model>` without `--api-format` |
| `doubao`, `ollama`, `azure`, `anthropic`, `google` | other clients | — | not considered |

Base URL and key: the config's `model_providers.<p>`; the environment variables `<P>_BASE_URL` and `<P>_API_KEY`
**override** the config file (`resolve_config_value`: CLI > env > file). Harbor writes both into the file and puts
the key in the environment too.

Headers (openai 1.86.0, httpx): `Host`, `Accept-Encoding: gzip, deflate`, `Connection: keep-alive`, `Accept:
application/json`, `Content-Type: application/json`, `User-Agent: OpenAI/Python 1.86.0`, `X-Stainless-Lang: python`,
`X-Stainless-Package-Version`, `X-Stainless-OS: Linux`, `X-Stainless-Arch: x64`, `X-Stainless-Runtime: CPython`,
`X-Stainless-Runtime-Version: 3.12.13`, `Authorization: Bearer <key>`, `X-Stainless-Async: false`,
`x-stainless-retry-count: 0`, `x-stainless-read-timeout: 600`, `Content-Length`. OpenRouter's `HTTP-Referer`/`X-Title`
only when `OPENROUTER_SITE_URL`/`OPENROUTER_SITE_NAME` are set (not under Harbor). openai 3.60 writes lower-case names in
another order (README).

## 2. Chat Completions route (`openrouter`)

Body keys (openai 1.86/2.16): `messages`, `model`, `max_tokens` (the config's `max_tokens`, 16,384; `max_completion_tokens`
only for Azure gpt-5/o3/o4), `n: 1`, `temperature` (0.7; left out for model names containing `o3`, `o4-mini`, `gpt-5`),
`tools`, `top_p` (0.95). No `stream`, no `tool_choice`, no `parallel_tool_calls`, no effort, no `top_k`.

| Message | Shape (key order as built) |
|---|---|
| system, user | `{"content":"…","role":"…"}` |
| assistant with calls | `{"role":"assistant","content":"<text or \"\">","tool_calls":[{"id":…,"function":{"name":…,"arguments":…},"type":"function"}]}` |
| assistant, text only | `{"content":"…","role":"assistant"}`; a reply with neither text nor calls adds nothing |
| tool | `{"content":"…","role":"tool","tool_call_id":"…"}` |
| tool definition | `{"function":{"name":…,"description":…,"parameters":{…}},"type":"function"}`; `parameters` as Trae builds it: `type`, `properties`, `required` (`required` left out when empty), each property `type`, `description`, then `enum`/`items` |

- **Argument text:** the reply's arguments are parsed (`json.loads`) and written back with `json.dumps(args)`:
  Python's defaults, `", "` and `": "`, `ensure_ascii=True`, key order as the model wrote it, floats as Python writes
  them. KIT's spaced ASCII text survives unchanged; anything else changes (t3: `{"command":"echo ü-ok; …"}` →
  `{"command": "echo ü-ok; …"}`).
- `content` of an assistant message with calls is the reply's text or `""` (never `null`, never left out).
- Reasoning (`reasoning_content`) in the reply is ignored and never sent back.
- Ids: the provider's, unchanged.

## 3. Responses route (`openai`)

Body keys (openai 1.86.0): `input`, `model`, `max_output_tokens` (16,384), `temperature` (same exception list),
`tools`, `top_p`. openai 2.16.0: `input`, `max_output_tokens`, `model`, …; 3.60.0: `model`, `input`, …. No `stream`,
no `store`, no `reasoning`, no `instructions` (the system prompt is an `input` item), no `tool_choice`,
no `parallel_tool_calls`.

| `input` item | Shape |
|---|---|
| system, user | `{"role":"system"\|"user","content":"…"}` |
| a reply's call | `{"arguments":"<as received>","call_id":…,"name":…,"type":"function_call","status":"completed","id":"fc_…"}` (`status`, `id` only when the response had them), one per `function_call` output item, in output order |
| a reply's text | `{"content":"…","role":"assistant","type":"message"}`, appended **after** the reply's calls (the text of all `output_text` parts of the last `message` item); none when the text is empty |
| a result | `{"type":"function_call_output","call_id":…,"output":"…"}` |
| the nudge | `{"role":"user","content":"It seems that you have not completed the task."}` |
| tool definition | `{"name":…,"description":…,"parameters":{…,"additionalProperties":false},"strict":true,"type":"function"}` |

- **Argument text: `as_sent`** (the output item's `arguments` string).
- Reasoning output items are dropped (neither replayed nor summarised).
- The history lives in the client (`message_history`), appended per step; each request sends all of it.

## 4. Retries and failures

- Trae's `retry_with` (both routes): **any exception** from the API call is retried up to `max_retries` (Harbor: 10)
  times, each after a random 3–30 s sleep, re-sending the identical body; then the step fails and the run ends.
- Inside it, the SDK's own retries (default 2, with `x-stainless-retry-count: 1, 2`) for connection errors, 408, 409,
  429, ≥500, with its backoff: up to 33 identical requests per step.
- Unparseable arguments: `json.loads` raises after the request succeeded, outside the retry: the step errors and the
  run ends (t3, t4: no further request).
- `max_steps` (200): then `Task execution exceeded maximum steps without completion.`; `task_done`: the run ends at
  once, other calls of that reply don't run.

## 5. The bytes (for the Python wire module)

httpx 0.28 writes `json=` bodies as `json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`:
compact, raw UTF-8, Python's escapes (`\n`, `\"`, `\\`, `\uXXXX` lowercase for other controls; U+2028/U+2029 raw).
The openai SDK builds the top-level dict from its keyword arguments (order above, `NOT_GIVEN` left out); everything
inside comes from Trae's dicts and TypedDicts in insertion order. A Python runner reproduces both routes with the
standard library; the only per-version difference is the top-level key order (pin the SDK).
