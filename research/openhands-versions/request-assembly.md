# OpenHands SDK 1.64.1: the request

Path: `Agent.step` → `prepare_llm_messages(state.view, condenser=None)` → `LLM.generate(messages, tools,
add_security_risk_prediction=True, store=False, call_context=…)` → `LLM.completion` → `select_chat_options` →
`litellm.completion` (1.108.18, provider `openai`) → the OpenAI SDK 2.54.0 → httpx. Sources:
`openhands-sdk/openhands/sdk/agent/agent.py`, `agent/response_dispatch.py`, `agent/utils.py`, `llm/llm.py`,
`llm/message.py`, `llm/options/chat_options.py`, `llm/options/common.py`, `llm/call_context.py`,
`llm/utils/model_features.py`. Everything below was observed in requests made by that code (`README.md`, Drivers).

## 1. One request per step, unstreamed

`POST <LLM_BASE_URL>/chat/completions` (`LLM_BASE_URL` = Harbor's `--base-url`, `/v1` included). `LLM.stream`
defaults to false: no `stream` key, the answer is one JSON body. No probe: model metadata comes from LiteLLM's local
tables (`get_litellm_model_info` queries `/v1/model/info` only for `litellm_proxy/` models; runtime metadata only
for OpenRouter). A step is one request and then its tool calls, executed one at a time (`tool_concurrency_limit=1`).

## 2. The body

```json
{"model":"kit.glm-5.3-flash","messages":[…],"max_completion_tokens":16384,"tools":[…],"prompt_cache_key":"<uuid>"}
```

- **Key order** `model, messages, max_completion_tokens, tools, [reasoning_effort,] prompt_cache_key` (litellm
  1.108.18 + openai 2.54.0). Compact JSON, UTF-8, non-ASCII as is (`json.dumps(body, separators=(",", ":"),
  ensure_ascii=False)` equals every captured body).
- `model`: LiteLLM strips `openai/`.
- `max_completion_tokens: 16384`: `LLM.max_output_tokens` unset and no advertised limit → `DEFAULT_MAX_OUTPUT_TOKENS_CAP`.
- `tools`: the four tools (`tools-1.64.1.json`), Chat Completions shape `{"type":"function","function":{"name",
  "description","parameters"}}`; no `tool_choice`, no `parallel_tool_calls`, no `strict`.
- `prompt_cache_key`: the conversation id (a random UUID4 per run) from the LLM call context; the same value is sent
  as header `x-litellm-session-id`. LiteLLM forwards it because its parameter table says `openai` models support it.
- **Not sent:** `temperature`, `top_p`, `top_k` (all `None` by default), `stop`, `reasoning_effort` (§4), `store`
  (LiteLLM drops `store=False`), `user`, `stream_options`.
- **Headers:** `user-agent: OpenAI/Python 2.54.0`, the `x-stainless-*` set (`x-stainless-async: false`,
  `x-stainless-raw-response: true`, `x-stainless-retry-count: 0` always, `x-stainless-read-timeout: 300.0`),
  `authorization: Bearer <key>`, and the SDK's own `http-referer: https://docs.all-hands.dev/`, `x-title: OpenHands`,
  `x-litellm-session-id: <uuid>`.

## 3. Messages

Built by `Message.to_chat_dict` with the **list serializer** (content as parts) because no capability rule sets
`force_string_serializer` for this model (the rule `glm*` matches the bare name `glm-…`, not `kit.glm-…`).

| Message | Shape (key order as sent) |
|---|---|
| system | `{"content":[{"type":"text","text":<static>},{"type":"text","text":<dynamic>}],"role":"system"}` |
| user | `{"content":[{"type":"text","text":<task>}],"role":"user"}` |
| assistant with text and calls | `{"content":[{"type":"text","text":<text>}],"role":"assistant","tool_calls":[…]}` |
| assistant, calls only (no or empty text) | `{"role":"assistant","tool_calls":[…]}` (no `content` key) |
| assistant, reasoning only / empty reply | `{"content":"","role":"assistant"}` (a **string** `""`), then the nudge (§5) |
| tool | `{"content":[{"type":"text","text":<result>}],"role":"tool","tool_call_id":<id>,"name":<tool>}`; errors have two parts (`tool-results.md` §1) |
| nudge / stuck messages | `{"content":[{"type":"text","text":…}],"role":"user"}` |

Tool calls: `{"id":<provider id>,"type":"function","function":{"name":<name>,"arguments":<text>}}`. The provider's
call ids are kept. Several calls of one reply stay in one assistant message; their tool messages follow in call order.

**Reasoning is never sent back**: `send_reasoning_content` is false for this model (true only for `kimi-k2-thinking`,
`gpt-oss`, `deepseek-reasoner`, … in `_MODEL_CAPABILITIES`), and no thinking blocks exist for a Chat Completions
`openai/` route. The reply's `reasoning_content` is kept in the event log only.

### The argument text of earlier calls

| The call | `arguments` sent back |
|---|---|
| valid (after alias resolution and repairs, `tool-results.md` §6) | `json.dumps(arguments)`: Python's default (`", "` and `": "` separators, `\uXXXX` escapes for non-ASCII, keys in the model's order, an inferred `command` first); string-typed `"false"`/`"5"` stay strings (pydantic coerces them only for execution); lists sent as JSON strings are decoded (`"[1, 2]"` → `[1, 2]`) |
| parses, but unknown tool or failed validation | the model's own text, byte for byte (e.g. `{"code":"print(1)"}`) and the model's tool name |
| does not parse (also after control-character sanitising) | `{"_openhands_malformed_tool_call": true, "error": "Error validating tool '<name>': <JSONDecodeError>. Arguments: unparseable JSON"}` |

Observed (`args`, `loop`): model text `{"security_risk":"LOW","command":"echo  ü ü","summary":"Echo"}` went back
as `{"security_risk": "LOW", "command": "echo  ü ü", "summary": "Echo"}`; `str_replace_editor` with
`{"path":…,"old_str":"Hello","new_str":"Hey"}` went back as `file_editor` with
`{"command": "str_replace", "path": …, "old_str": "Hello", "new_str": "Hey"}`.

## 4. Reasoning effort

`select_chat_options` adds `reasoning_effort` only if `get_features(model).supports_reasoning_effort`: caller
override (`LLM.capability_overrides`) > endpoint metadata > the SDK's table > LiteLLM's supported parameters with
`reasoning_effort` filtered out for models not known to reason. For `openai/kit.glm-5.3-flash` it is false, so
**Harbor's `LLM_REASONING_EFFORT=high` is dropped silently**. With `LLM_CONFIG` carrying
`{"capability_overrides": {"supports_reasoning_effort": true}}` (`--ak config=…`) the body gains
`"reasoning_effort":"high"` after `tools` (scenario `effort`), and LiteLLM is told to allow it
(`allowed_openai_params`). When effort is supported, sampling parameters are also dropped (none are set anyway).

## 5. Reply handling and run end

`classify_response`:

- **tool calls** → each call becomes an `ActionEvent` (or an error, `tool-results.md`), then executed; next step.
- **content only** → `MessageEvent`, conversation `FINISHED` ("agent replied with a message"): **the run ends**.
- **reasoning only / empty** → the assistant message `{"content":"","role":"assistant"}` is kept and the user nudge
  "Your last response did not include a function call or a message. Please use a tool to proceed with the task." is
  added; next step.
- `finish` call → the conversation finishes after the call (its observation is not sent anywhere).
- Content-policy errors → a user message "Your previous response was blocked by the model's content filter. Please
  continue, rephrasing to avoid the flagged content."; `FunctionCallValidationError` from the LLM layer → its text as a
  user message.
- `LLMContextWindowExceedError` / malformed-history errors → with no condenser (Harbor), the error propagates and the
  run ends.
- The stuck detector (on by default) may add an environment user message after repeated identical errors ("You've
  called `<tool>` with the same arguments <n> times in a row and gotten the same error each time: …", or "Your calls to
  `<tool>` have failed validation <n> times without resolving the failing fields. …") or set `STUCK` and end the run;
  `max_iteration_per_run` 500 (Harbor's `MAX_ITERATIONS` unset).

## 6. Retries

The OpenAI client is built with `max_retries=0` (every attempt has `x-stainless-retry-count: 0`); the SDK's tenacity
loop retries up to `num_retries=5` times on retryable errors (rate limits, 5xx, connection errors, timeouts), waiting
`retry_multiplier=8` × 2^n clamped to [8, 64] s; a `Retry-After` longer than 64 s stops retrying. Scripted check
(`retry`): two 500s then success gave **3 identical bodies**, about 8 s and 16 s apart. Per-attempt timeout 300 s.

## 7. Example

`example-request-1.64.1.json`: the first request (regex-log), the messages of the 10th request of `loop` (every
message shape above), and a condensation request (not under Harbor).
