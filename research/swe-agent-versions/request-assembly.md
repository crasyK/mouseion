# SWE-agent: the request

Path: `DefaultAgent.step` → `forward_with_handling(self.messages)` → `LiteLLMModel.query` (tenacity) →
`_single_query` → `litellm.completion(model, messages, temperature, top_p, api_version, api_key, fallbacks,
**completion_kwargs, api_base, tools, n)` → LiteLLM's `openai` provider → OpenAI SDK 3.59.0 (`httpx2`). Observed in
requests captured from SWE-agent's own code (`drivers/swe_side.py`, main `3ea751c`, litellm 1.111.0).

## 1. One request per model call, unstreamed

`POST <api_base>/chat/completions`, `Content-Type: application/json`, no `stream`. One per step, plus one per re-ask
(§4) and per retry (§6). Nothing else goes to the endpoint (`side-calls.md`).

## 2. The body

```json
{"model":"kit.glm-5.3-flash","messages":[…],"temperature":1.0,"tools":[…3…],"reasoning_effort":"high"}
```

- Key order `model, messages, temperature, tools, reasoning_effort` under litellm 1.111.0/openai 3.59.0; sorted
  (`messages, model, reasoning_effort, temperature, tools`) under litellm 1.103.5/openai 2.54.0 (README).
- Compact JSON, UTF-8, non-ASCII as is.
- `temperature` `1.0`: Harbor's patch writes YAML `1`, pydantic's float field makes it `1.0`. Without an effort it
  would be SWE-agent's default `0.0` and `top_p` `1.0`.
- `top_p: null`, `n: null`, `api_version: null`, `fallbacks: []` are dropped by LiteLLM. `custom_llm_provider`,
  `api_key`, `api_base`, `extra_headers` are LiteLLM's.
- No `max_tokens` (only for Anthropic models), no `tool_choice`, `parallel_tool_calls`, `stop` (the config's `stop` is
  never passed), `stream_options`.
- **Headers:** `authorization: Bearer <key>`, `user-agent: swe-agent/1.1.0` (main; v1.1.0: `OpenAI/Python 3.59.0`),
  `x-stainless-lang/package-version/os/arch/runtime/runtime-version/async`, `x-stainless-raw-response: true`,
  `x-stainless-retry-count`, `x-stainless-read-timeout: 600.0`. No session header.

## 3. The messages

`self.messages` = the agent's history filtered to this agent, passed through the history processors (default.yaml:
one, `cache_control` with `last_n_messages: 2`), then `_history_to_messages`:

| Message | Shape | From |
|---|---|---|
| system | `{"role":"system","content":<string>}` | `system_template` |
| first user | `{"role":"user","content":[{"type":"text","text":<instance message>, ("cache_control":{"type":"ephemeral"})}]}` | `instance_template` |
| assistant | `{"role":"assistant","content":<message.content or "">,"tool_calls":[<the provider's calls>]}` | the reply |
| tool | `{"role":"tool","content":[{"type":"text","text":<observation>}],"tool_call_id":<id>, ("cache_control":{"type":"ephemeral"})}` | `next_step_template` etc. |

**Cache-control marks change the shapes for good.** Before each request the processor walks the history backwards,
clears old marks and marks the last two user/tool messages. Marking turns a string `content` into a one-part list (a
user message gets `cache_control` inside the part; a tool message, "workaround for weird bug", on the message itself).
It mutates the stored history, so when the mark moves on, the message **stays a list** without the mark. Result in
every request: the system message a string; the first user message and every tool message one-part lists; the last
two of those carry `cache_control`. LiteLLM's `openai` provider forwards both kinds of mark unchanged (captured), so
KIT receives Anthropic-style cache marks it ignores. (Token counting strips them; the request keeps them.)

**The assistant message is rebuilt, not re-sent.** SWE-agent keeps only `message.content or ""` and the tool calls
(`call.to_dict()`), so: `content` `null` becomes `""`; a leading `<think>…</think>` that LiteLLM moved into
`reasoning_content` is gone; **`reasoning_content`/`reasoning` are never sent back**; `provider_specific_fields` and
`refusal` are dropped. Tool calls keep the provider's extras first (`{"index":0,"function":{"arguments","name"},"id",
"type"}`) and **the model's argument text byte for byte** (spaces, key order, `ü` escapes; checked).
`thinking_blocks` would be added for Anthropic-style replies (main only); KIT gives none.

Exactly one tool call per accepted reply, so one tool message per assistant message.

## 4. A reply SWE-agent can't use: the re-ask

`FunctionCallingParser` accepts exactly one call, of a known tool, with JSON-object arguments (a dict is taken as is),
all required arguments present and no unknown ones (a multi-line tool's end marker is ignored). Then
`should_block_action` and SWE-ReX's `bash -n` check (inside the run) can refuse the resulting command. On any of these
`forward_with_handling` re-asks **with a temporary history**: `self.messages + [{"role":"assistant","content":
<reply text>}, {"role":"user","content":<error>}]` (text only: the failed reply's calls are left out; both strings, no
cache marks since the processor already ran). If the next reply is good, neither temporary message ever appears again
(the accepted reply goes into the history in its place); if it fails too, the next re-ask is again `self.messages` plus
only the newest failed reply and its error. Three failures in a row (`max_requeries`) end the run (`exit_format`) with
an autosubmission; no further request.

Error texts as rendered (the parser's Jinja `error_message`; checked by rendering each branch):

| Cause | Text |
|---|---|
| no call | `Your last output did not use any tool calls!\nPlease make sure your output includes exactly _ONE_ function call!\nYou must invoke the function directly using the function call format.\nYou cannot invoke commands with ```, you have to use the function call format.\nIf you think you have already resolved the issue, please submit your changes by running the `submit` command.\nIf you think you cannot solve the problem, please run `exit_forfeit` (if available) or `submit`.\nElse, please continue with a new tool call!` |
| two or more calls | `Your last output included multiple tool calls!\nPlease make sure your output includes a thought and exactly _ONE_ function call.` |
| unexpected argument | `Your action could not be parsed properly: Unexpected argument(s): <names>.\nMake sure your function call doesn't include any extra arguments that are not in the allowed arguments, and only use the allowed commands.` |
| unknown tool, bad JSON, missing argument | `Your action could not be parsed properly: <Command 'x' not found in list of available commands. \| Tool call arguments are not valid JSON. \| Required argument(s) missing: <names>>.\n` (the `else` branch keeps a trailing newline) |
| blocked | `Operation '<action>' is not supported by this environment.` |
| `bash -n` fails | `Your bash command contained syntax errors and was NOT executed. Please fix the syntax errors and try again. This can be the result of not adhering to the syntax for multi-line commands. Here is the output of \`bash -n\`:\n<stdout>\n<stderr>` |

A content-policy error re-samples the same history (counts as a failure). `_RetryWithOutput`/`_RetryWithoutOutput`
tokens from tools re-ask too (no default tool prints them).

## 5. How a run ends

- **Submitted:** an observation containing `<<SWE_AGENT_SUBMISSION>>` (the second `submit`, `tool-results.md`); no
  further request.
- `exit` as the whole action: `exit_command`, no request.
- `exit_format` (§4), `exit_context` (a 400 whose message LiteLLM maps to `ContextWindowExceededError`, checked: one
  request), `exit_cost` (cost limits; off once the wrapper sets 0), `exit_command_timeout` (3 timeouts in a row),
  `exit_total_execution_time` (1,800 s of commands), `exit_api` / `exit_error` (anything else after the retries). Each
  runs the autosubmission (`git add -A && git diff --cached > /root/model.patch` as a subprocess) and stops.
- No step limit.

## 6. Retries

Two layers, every attempt with **the same body** (checked; only `x-stainless-retry-count` changes):

- The OpenAI SDK retries 408/409/429/5xx and connection errors twice (its own ~0.4–1 s backoff), not 400.
- Then tenacity: up to **20 attempts** (`retry.retries`), `wait_random_exponential(min 10, max 120)` s, retried on
  everything except context-window, cost, `RuntimeError`, LiteLLM's `UnsupportedParams`, `NotFound`,
  `PermissionDenied`, `APIError`, `ContentPolicyViolation`, `AuthenticationError`, `TypeError`, `IndexError`,
  `ModelConfigurationError`. A plain **400 is retried** (checked: 6 identical 400s, waits 10–22 s); a 500 or 429 is
  retried three times per tenacity attempt. A stalled answer waits LiteLLM's 600 s, then is retried.

## 7. Example

`example-request-main-3ea751c.json` (5,809 bytes, verbatim): request 4 of the `main` scenario: system; the instance
message as a list without its mark; two accepted turns (`bash ls -la /app`; `str_replace_editor view` with
`view_range` `[1, 5]` as the model spaced it), their tool results as marked lists; then the re-ask after a reply
without a call: the reply's text as an assistant string and the "did not use any tool calls" error as a user string.
