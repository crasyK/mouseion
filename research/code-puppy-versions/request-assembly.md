# Code Puppy 0.0.971: request assembly

From the captured bodies (`drivers/`, scenarios `text`, `tools`, `toolshigh`, `shapes`, `empty`, `errors`) and the
source of pydantic-ai 2.64.0 (`models/openai.py`, `messages.py`, `tool_manager.py`), Code Puppy
(`model_factory.py`, `pydantic_patches.py`, `_pydantic_tool_helpers.py`) and the OpenAI SDK 3.60.0.
`example-request-0.0.971.json` is the 5th request of `toolshigh` (Harbor's config plus the effort setting of
`harbor.md` §4), with the working directory as `${CWD}` and the id as `${AGENT_ID6}`.

## 1. Transport

- `POST {base_url}/chat/completions`, base URL from `extra_models.json` `custom_endpoint.url` (Harbor's `--base-url`
  verbatim, so `/v1/chat/completions` for the proxy URL).
- Client: OpenAI SDK `AsyncOpenAI` over an `httpx2` async client (Code Puppy's `create_provider_async_client`,
  timeout 180 s, wrapped in Code Puppy's retry transport).
- Headers in the order received: `Host`, `Accept-Encoding: gzip, deflate`, `Connection: keep-alive`,
  `authorization: Bearer <CODE_PUPPY_API_KEY>`, `accept: application/json`, `content-type: application/json`,
  `user-agent: Code-Puppy/0.0.971` (Code Puppy's `patch_user_agent`; `KimiCLI/0.63` for model names containing
  "kimi"), `x-stainless-lang: python`, `x-stainless-package-version: 3.60.0`, `x-stainless-os: Linux`,
  `x-stainless-arch: x64`, `x-stainless-runtime: CPython`, `x-stainless-runtime-version: 3.13.14`,
  `x-stainless-async: async:asyncio`, `x-stainless-retry-count: 0` (1, 2 on SDK retries),
  `x-stainless-read-timeout: 180`, `Content-Length`. Library and Python versions are on the wire: they must be pinned.
- Body: compact JSON (no spaces), UTF-8 not escaped (`ü`, `U+2028` raw), one line.

## 2. Body keys and values

Order: `model, stream, messages, max_completion_tokens, stream_options, tool_choice, tools`, then `extra_body`
merged by the SDK: `thinking, reasoning_effort`.

| Key | Value | Why |
|---|---|---|
| `model` | `kit.glm-5.3-flash` | `extra_models.json` `name` |
| `stream` | `true` | `enable_streaming` default true |
| `max_completion_tokens` | `19200` | `max_tokens` from `get_model_max_output_tokens`: no per-model setting, no catalog entry, no models.dev match for the custom name → 15 % of the context length (128,000 default) = 19,200; at 40,000 → 6,000; at 12,000 → 2,048 (the heuristic is clamped to [2048, 65536]). pydantic-ai sends `max_tokens` as `max_completion_tokens` |
| `stream_options` | `{"include_usage":true}` | pydantic-ai, streaming |
| `tool_choice` | `"auto"` | pydantic-ai with function tools and a text output |
| `tools` | 17, `{"type":"function","function":{"name","description","parameters"}}`, no `strict` | `_custom_openai_chat_profile` turns strict off (`supports_strict_tool_definition` false) |
| `thinking` | `{"type":"enabled","clear_thinking":false}` | **the model name contains `glm-5.3`** (`model_utils.supports_glm_thinking`, GLM ≥ 4.5): Zhipu's deep-thinking switch in `extra_body` (`model_factory.make_model_settings`) |
| `reasoning_effort` | `"max"` with Harbor's config; `"high"` with `…_glm_reasoning_effort = high` | GLM ≥ 5.2: `extra_body.reasoning_effort = glm_reasoning_effort` setting, default `"max"`. Harbor's `model_settings_<m>_reasoning_effort = high` is read but **dropped**, because `model_supports_setting(m, "reasoning_effort")` is false for this name |

Absent: `temperature`, `top_p`, `seed`, `parallel_tool_calls` (sent `false` only when yolo is off; Harbor runs
`--yolo true`), `user`, `metadata`, `store`.

The tool set and settings are the same on every main-agent request. Sub-agent requests carry their own tools and
the same settings. The compaction summarizer sends a different, minimal body (`compaction.md`).

## 3. Messages

`[system, user(task), (assistant, tool…)*]`, mapped by pydantic-ai `OpenAIChatModel._map_messages`:

- **system**: one message (`prompt-assembly.md`).
- **user**: `{"role":"user","content":"<rewritten task>"}`.
- **assistant**: keys in this order: `role`, `reasoning_content` (if the reply had reasoning), `content`, `tool_calls`.
  - `content`: the reply's text; `null` when there was none (also when the stream sent `""`).
  - `reasoning_content`: the streamed reasoning, under the field name it arrived in (`reasoning_content` for KIT;
    pydantic-ai reads `reasoning` and `reasoning_content`). Text inside `<think>…</think>` in `content` stays in
    `content` verbatim.
  - **Back-fill** (pydantic-ai `openai_chat_send_back_thinking_parts='auto'`): after mapping, if exactly one reasoning
    field name occurs among the assistant messages, every tool-calling assistant message **after the last user
    message** that lacks it gets `"reasoning_content":""` — appended **after** `tool_calls` (dict insertion order).
    A newer user message (e.g. the compaction summary) ends the back-fill for the turns before it.
  - `tool_calls`: `{"id","type":"function","function":{"name","arguments"}}`, ids as streamed (KIT's
    `chatcmpl-tool-…`; ids outside `^[a-zA-Z0-9_-]+$` would be rewritten by the compaction capability's
    `sanitize_tool_call_ids` with Python's salted `hash`).
- **tool**: `{"role":"tool","tool_call_id","content"}`, one per call in call order (`tool-results.md`).
- A reply with neither text nor calls (reasoning only) is **dropped** from history and pydantic-ai appends
  `{"role":"system","content":"Please return text or call a tool."}` before asking again (`empty` scenario).

## 4. Argument text of earlier calls

pydantic-ai renders every `ToolCallPart` with `args_as_json_str()` = `pydantic_core.to_json(args_as_dict())`:
compact, key order of the parsed object, `1.0` stays `1.0`, non-ASCII raw. What `args` holds by then depends on what
happened to the call (scenario `shapes`, all in one reply):

| Model sent | History carries | Rule |
|---|---|---|
| `{"directory": ".", "recursive": false}` | `{"directory":".","recursive":false}` | validated, ran: written back |
| `{"timeout": 30, "command": "echo hello; seq 1 3"}` | `{"command":"echo hello; seq 1 3","cwd":null,"timeout":30,"background":false}` | **schema order, defaults filled** (`_writeback_tool_args`: `call.args = json.dumps(validated_args)` after the pre-tool hooks; then re-serialized compactly) |
| `{"command": "echo \u00fc café / \u2028", "timeout": "30"}` | `{"command":"echo ü café / <U+2028>","cwd":null,"timeout":30,"background":false}` (U+2028 raw) | `\u` escapes decoded, `"30"` coerced to `30` |
| `{"replacements": [{"new_str": "2nd", "old_str": "second"}], "file_path": "notes.txt"}` | `{"file_path":"notes.txt","replacements":[{"new_str":"2nd","old_str":"second"}]}` | top level in schema order; nested objects as sent, nested defaults (`replace_all`) not filled |
| `{"start_line": 1}` (missing field) | `{"start_line":1}` | failed validation: no write-back, model order |
| `{"file_path": "notes.txt", "num_lines": 1.0, "extra": 5}` | `{"file_path":"notes.txt","num_lines":1.0,"extra":5}` | failed (`extra_forbidden`): as sent, compact |
| `[1, 2]` | `{"INVALID_JSON":"[1, 2]"}` | not an object |
| `not json at all` | `{"INVALID_JSON":"not json at all"}` | not JSON (json_repair's result rejected: not an object) |
| `{"file_path": "notes.txt"` (cut off) | `{"file_path":"notes.txt","start_line":null,"num_lines":null}` | `json_repair` fixed it, then validated and ran |
| `{"arguments": {}}` to `list_agents` | `{}` | envelope unwrapped (`_unwrap_arguments_envelope`) |
| `` (empty) to `list_files` | `{"directory":".","recursive":true}` | empty = `{}`, defaults filled |
| `{"command": "ls"}` to unknown `bash` | `{"command":"ls"}` | unknown tool: no write-back |

None of Fausth 0.7's three forms covers the first rows (`README.md`, rebuild notes).

## 5. Streaming

SSE `data:` chunks parsed by the OpenAI SDK; pydantic-ai assembles parts: `reasoning_content`/`reasoning` deltas →
`ThinkingPart`, `content` → `TextPart`, `tool_calls` deltas by `index` → `ToolCallPart` (arguments concatenated as
strings). Usage from the final chunk (`include_usage`). A reply cut at `length` keeps whatever argument text arrived;
`json_repair` may then complete it and the call **runs**.

## 6. Retries resend the same body

`errors` scenario: a 500 was retried by the OpenAI SDK after 0.44 s (`x-stainless-retry-count: 1`), a 429 by Code
Puppy's transport after 1.0 s ("HTTP retry: 429 received. Waiting 1.0s (attempt 1/5)"), a 400 ended the run
("Error executing prompt: status_code: 400 …", exit 0, no usage file). Bodies identical byte for byte; only
`x-stainless-retry-count` changes (`side-calls.md`).
