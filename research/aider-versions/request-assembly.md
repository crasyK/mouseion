# Aider 0.86.2: the request

Path: `Coder.send_message` → `Coder.send` → `Model.send_completion` → `litellm.completion(**kwargs)` (litellm
1.81.10, provider `openai` because the model name starts with `openai/`) → the OpenAI SDK 2.20.0
(`chat.completions.with_raw_response.create`) → httpx 0.28.1. Side requests (commit message, summary) go through
`Model.simple_send_with_retries` → the same `send_completion` with `stream=False`. Everything below was observed in
requests made by Aider's own code (`README.md`, Drivers).

## 1. Endpoint, tools

`POST <api_base>/chat/completions`, `api_base` from Harbor's model-settings file
(`http://…/r/<trial>/v1`). **No `tools`, no `tool_choice`, no `functions`:** `WholeFileCoder.functions` is `None`.
`tools-0.86.2.json` is `[]`. (Aider has function-calling coders, `wholefile_func` and `editblock_func`, but they are
not selectable by `--edit-format` defaults and are not used.)

## 2. The body

```json
{"messages":[…],"model":"kit.glm-5.3-flash","stream":true,"temperature":0}
{"messages":[…],"model":"kit.glm-5.3-flash","stream":true,"temperature":0,"reasoning_effort":"high"}   (effort forced)
{"messages":[…],"model":"kit.glm-5.3-flash","temperature":0}                                          (commit/summary)
```

- **Key order** `messages, model, stream, temperature` then the `extra_body` keys (litellm 1.81.10's
  `OpenAIGPTConfig` with openai 2.20.0). Compact JSON, UTF-8, non-ASCII as is, no trailing newline
  (`json.dumps(body, separators=(",", ":"), ensure_ascii=False)` equals every captured body).
- `model`: LiteLLM strips `openai/`.
- `stream: true` for main requests (`--stream` default; `Model.streaming=True`); side requests omit the key.
  No `stream_options`.
- `temperature: 0` always (`use_temperature=True`, `Coder.temperature=None` → 0).
- No `max_tokens`, `top_p`, `user`, `n`, `stop`, `parallel_tool_calls`.
- **Reasoning effort:** Harbor passes `--reasoning-effort high` (from `--ak reasoning_effort=high`). `main.py` applies
  it only if `--no-check-model-accepts-settings` is given or the model's `accepts_settings` lists `reasoning_effort`
  (empty for an unknown model); otherwise it prints "Warning: openai/kit.glm-5.3-flash does not support
  'reasoning_effort', ignoring." and nothing is sent. When applied, `set_reasoning_effort` puts it into
  `extra_params["extra_body"]["reasoning_effort"]`, which the OpenAI SDK merges at the end of the body, on **every**
  request including commit and summary requests. (`--thinking-tokens` would send `thinking: {type, budget_tokens}`.)
- `timeout` 600 s (`models.request_timeout`; Harbor passes no `--timeout`) is LiteLLM's, not the body's.
- **Headers:** `accept-encoding: gzip, deflate`, `connection: keep-alive`, `accept: application/json`,
  `content-type: application/json`, `user-agent: OpenAI/Python 2.20.0`, `x-stainless-lang/package-version/os/arch/
  runtime/runtime-version` (`python`, `2.20.0`, `Linux`, `x64`, `CPython`, `3.12.x`), `authorization: Bearer <key>`,
  `x-stainless-async: false`, `x-stainless-raw-response: true`, `x-stainless-retry-count: <n>`,
  `x-stainless-read-timeout: 600.0`. No session header (Harbor sets none for Aider).

## 3. Messages

Plain `{"role","content"}` dicts, content always a string (no parts, no `name`, no `tool_calls`, no reasoning
fields): the rendering of `prompt-assembly.md` §2. Assistant messages in the history are Aider's **kept reply text**
(§4) or its canned acknowledgements.

## 4. The reply: streaming parser and what is kept

`show_send_output_stream` reads each chunk's `choices[0]`:

- `finish_reason == "length"` → `FinishReasonLength`: with no `supports_assistant_prefill` in the model info (unknown
  model) the turn ends ("exhausted"); Aider adds assistant "FinishReasonLength exception: you sent too many tokens"
  only if the last `cur` message is a user message (it is not, once a partial reply was kept). No continuation
  request.
- `delta.function_call` is accumulated (unused here); **`delta.tool_calls` are ignored** (a tool-call-only reply
  arrives as an empty reply: "Empty response received from LLM", nothing kept, no edits, the run ends).
- `delta.reasoning_content` (else `delta.reasoning`): the first piece opens
  `<thinking-content-7bbeb8e1441453ad999a0bbba8a46d4b>\n\n`, the rest is appended raw.
- `delta.content`: the first content after reasoning first closes the tag with `\n\n</thinking-content-…>\n\n`.

At the end `remove_reasoning_content` deletes `<tag>.*?</tag>` (DOTALL) and **`.strip()`s** the whole text; if a
closing tag remains without an opening one, everything before it is dropped. So the kept assistant text is the
model's content, stripped of leading/trailing whitespace; **reasoning is never sent back**. Edge case: a reply with
reasoning and no content keeps `<thinking-content-…>\n\n<reasoning>` (opening tag, no closing tag), stripped, as its
assistant text; it is then sent back verbatim in later requests.

The kept text is added as `{"role":"assistant","content":<text>}` only when non-empty. Non-streamed answers (side
requests) take `choices[0].message.content` (reasoning read the same way, then removed).

## 5. A turn, and how a `--message` run ends

`Coder.run(with_message)` → `run_one`: preprocess the input (file mentions, URLs), then `send_message`; after each
reply, in this order:

1. if the reply names repo files not yet in the chat → add them, set the reflection "I added these files to the
   chat: …" and stop processing this reply (**its edits are not applied**);
2. `reply_completed()` (no-op for `whole`);
3. `apply_updates()`: parse the listings, ask (`--yes`) to create or edit files outside the chat, write them; a
   `ValueError` (malformed listing) or other exception becomes the reflection text;
4. if anything was written: `auto_commit` (commit-message side request), `move_back_cur_messages(<commit note>)`
   (may start the summary thread);
5. if a reflection is pending → next request;
6. lint the written files; lint errors → `auto_commit(…, context="Ran the linter")` (commits only if the linter
   changed files), "Attempt to fix lint errors?" (yes) → the errors become the reflection;
7. `run_shell_commands()`: none in `whole`; in other formats `--yes` refuses them (`explicit_yes_required`).

`run_one` loops while there is a reflection, at most **3 reflections** ("Only 3 reflections allowed, stopping.").
Then `main()` returns and the process exits — after joining the summary thread if one is running (non-daemon).
Other ends: a request error that is not retried (`BadRequestError`, `NotFoundError`, `ContextWindowExceededError`
(sets exhausted), …) prints and ends the turn; `KeyboardInterrupt`.

## 6. Retries

On a LiteLLM exception marked retryable (`aider/exceptions.py`: `APIConnectionError`, `APIError`,
`BadGatewayError`, `InternalServerError`, `RateLimitError`, `ServiceUnavailableError`, `Timeout`, …; not `BadRequestError`, `NotFoundError`, `ContextWindowExceededError`, `AuthenticationError`) Aider sleeps `retry_delay` (0.125 s
doubled before each retry: 0.25, 0.5, 1, 2, 4, 8, 16, 32 s; above 60 it stops) and re-sends **the same
`messages` list**. Inside each attempt the OpenAI SDK retries twice itself (`x-stainless-retry-count` 0, 1, 2).
Scripted check (`retry`): four 500s then success gave 5 identical bodies with retry counts 0, 1, 2, 0, 1. Side
requests retry the same way (`simple_send_with_retries`). Worst case 27 identical bodies per request.

## 7. Example

`example-request-0.86.2.json`: the first request of Terminal-Bench regex-log in an empty repo (effort forced), the
commit-message request after its edit, and a third main request from the `first` scenario (lint and file-mention
reflections, history after a commit).
