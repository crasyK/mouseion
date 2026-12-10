# mini-swe-agent 2.4.6: the request

Path: `DefaultAgent.query` → `LitellmModel.query` → `litellm.completion(model, messages, tools=[BASH_TOOL],
**model_kwargs)` → LiteLLM's `openai` provider (`OpenAIGPTConfig.transform_request`) → the OpenAI SDK's
`chat.completions.with_raw_response.create` → httpx. Versions: litellm 1.111.0, openai 3.59.0, httpx 0.28.1 (README).
Everything below was observed in requests captured from mini-swe-agent's own code (`checks/mini_side.py`).

## 1. One request per step, unstreamed

`POST <api_base>/chat/completions`, `Content-Type: application/json`, no `stream`. One per step; a step is one model
call followed by its tool calls. Nothing else goes to the endpoint (`side-calls.md`).

## 2. The body

```json
{"model":"kit.glm-5.3-flash","messages":[…],"tools":[{"type":"function","function":{"name":"bash","description":"Execute a bash command","parameters":{"type":"object","properties":{"command":{"type":"string","description":"The bash command to execute"}},"required":["command"]}}}],"reasoning_effort":"high"}
```

- **Key order** `model, messages, tools, reasoning_effort` (litellm 1.111.0 with openai 3.59.0). Under litellm 1.103.5
  with openai 2.54.0 (the board's) the same body came out as `messages, model, reasoning_effort, tools`: equal JSON,
  other bytes. The rebuild writes the 1.111.0 order.
- Compact JSON, UTF-8, non-ASCII as is (`ensure_ascii=False`), no trailing newline.
- `model`: LiteLLM strips the `openai/` provider prefix.
- `reasoning_effort`: Harbor's effort, kept by LiteLLM's `OpenAIUnknownModelConfig` (`harbor.md` §3). No `max_tokens`,
  `temperature`, `tool_choice`, `parallel_tool_calls`, `stream_options` or `user`. `drop_params`, `timeout`,
  `api_key`, `api_base`, `custom_llm_provider` and `extra_headers` are LiteLLM's, not the body's.
- **Headers:** `authorization: Bearer <key>`, `x-session-id: <trial>__agent` (Harbor), the SDK's `user-agent:
  OpenAI/Python 3.59.0`, `x-stainless-lang/package-version/os/arch/runtime/runtime-version/async`,
  `x-stainless-raw-response: true`, `x-stainless-retry-count: <n>`, `x-stainless-read-timeout: 3600.0`.

## 3. The messages

mini keeps one list and sends all of it every time (no compaction, no pruning). Each kept message minus mini's
`extra` member:

| Message | Shape | From |
|---|---|---|
| system | `{"role":"system","content":"You are a helpful assistant that can interact with a computer."}` | `format_message(role="system", content=…)` |
| first user | `{"role":"user","content":<instance_template rendered>}` | `prompt-assembly.md` §2 |
| assistant | the reply message as LiteLLM parsed it, `model_dump()`ed, None values dropped (below) | `response.choices[0].message.model_dump()` |
| tool | `{"content":<observation>,"tool_call_id":<id>,"role":"tool"}` (that key order) | `format_toolcall_observation_messages` |
| format error | `{"role":"user","content":<format_error_template rendered>}` | `FormatError` (§4) |

**The assistant message is the provider's reply, not a rendering.** LiteLLM builds a `Message` from
`choices[0].message` and mini stores its `model_dump()`; on the next request LiteLLM drops the None-valued keys
(`strip_none_values_from_message`). What comes back, checked against LiteLLM on 21 reply shapes (the rebuild's
`wire.resend`, `checks/first_check.py`):

- key order `content, role, tool_calls, function_call, (audio, images), reasoning_content, thinking_blocks,
  reasoning_items, provider_specific_fields, annotations, refusal`; each only when not None;
- `content` null → no `content` key; `""` stays `""`. A leading `<think>…</think>` in the text (when the reply has no
  reasoning field) is cut out and becomes `reasoning_content`;
- `reasoning_content`: the reply's `reasoning_content`, else its `reasoning` (vLLM's newer name), **sent back for every
  earlier turn**, `""` included;
- tool calls: `{<provider extras such as "index">, "function": {"arguments", "name"}, "id", "type": "function"}`, the
  extras first; **`arguments` is the model's own text, byte for byte** (no re-serialisation: spaces, key order and
  `ü` escapes stay as the model wrote them);
- `provider_specific_fields`: the reply's own `provider_specific_fields` plus every key of the message LiteLLM's
  `Message` doesn't know (e.g. `reasoning`, `foo`), plus `thinking_blocks` and non-URL annotations; left out when
  empty. KIT's proxy sends `"provider_specific_fields":{"reasoning":null}` on its unstreamed answers (Hermes's title
  calls), which then goes back as is, `null` inside included. With two or more unknown keys their order follows a
  Python set's iteration (varies with `PYTHONHASHSEED`);
- `refusal` only when not null, last.

The board's trial confirms the sizes: with its answers, mini-swe-agent re-sends `reasoning_content` and
`provider_specific_fields: {"refusal": null}` for each turn, and all 8 request sizes match the board's meter.

Parallel calls: every call of a reply runs, in order, and each gets its own tool message in call order.

## 4. A reply without a valid bash call (FormatError)

`parse_toolcall_actions` rejects a reply when it has no tool calls, or when any call's arguments don't parse
(`json.loads`), its name isn't `bash`, or the parsed arguments aren't an object with `command`. The error texts are
concatenated without spaces, then stripped: `Error parsing tool call arguments: <CPython 3.12 json error>.`,
`Unknown tool '<name>'.`, `Missing 'command' argument in bash tool call.`; with no calls, `No tool calls found in the
response. Every response MUST include at least one tool call.` (CPython 3.13+ words trailing commas differently; the
rebuild reproduces 3.12's text.)

Then **the reply is not kept** (the exception is raised inside `model.query`, before `add_messages`): the model never
sees it again. Only `format_error_template`, rendered with `error`, `has_tool_calls`, `finish_reason`, is appended as a
plain user message, and the next request goes out at once. Several format errors in a row are separate user messages
(not merged). None of the reply's calls run, not even the valid ones. After **3 in a row**
(`max_consecutive_format_errors`) the run ends (`RepeatedFormatError`) without a further request; a clean step resets
the count. The cut-off branch of the template (`finish_reason` `length`, or `tool_calls` with no calls) is chosen by
LiteLLM's finish reason (`stop` with calls becomes `tool_calls`).

## 5. How a run ends

- **Submitted:** a command whose output, after leading whitespace, starts with the line
  `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` and which exited 0 (`LocalEnvironment._check_finished`). The reply's later
  calls don't run; no further request. The submission is the rest of the output.
- `RepeatedFormatError` (§4).
- An exception: LiteLLM's `ContextWindowExceededError`, `AuthenticationError`, `NotFoundError`,
  `PermissionDeniedError`, `UnsupportedParamsError` end the run at once (mini's `abort_exceptions`); any other error
  after the retries (§6). On the board, runs into a full context window end so (`board-trajectories/wire`).
- No step, cost or time limit under Harbor (`step_limit 0`, `--cost-limit 0`, `wall_time_limit_seconds 0`); Harbor's
  agent timeout kills the process.

## 6. Retries

The OpenAI SDK retries a failed request twice (408, 409, 429, 5xx, connection errors; `x-stainless-retry-count` 0,
1, 2; its own short backoff). Then LiteLLM raises, and mini's tenacity loop calls LiteLLM again: up to 10 attempts
(`MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT`), waits `wait_exponential(min 4, max 60)`: 4, 4, 4, 8, 16, 32, 60, 60, 60 s;
the abort exceptions above are not retried (a 400 is). **Every attempt sends the same body** (only the retry-count
header changes). Scripted check: 500 ×4 then 429 then 200 gives six identical bodies with retry counts 0, 1, 2, 0, 1,
2. LiteLLM's timeout is 3,600 s per attempt (Harbor), so a stalled answer waits an hour; the board saw mini wait out
its meter's 1,800 s.

## 7. Example

`example-request-2.4.6.json`: request 4 of the `main` scenario (KIT-like answers): the system and user messages, an
assistant turn with text and reasoning, a turn with two parallel calls and null content, their results (one a
timeout), and a format-error user message for the reply without a call that came next.
