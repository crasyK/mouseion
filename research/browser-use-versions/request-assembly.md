# browser-use 1.0.12: request assembly

Every model request goes through Pydantic AI 2.66.0's `OpenAIChatModel` (provider `openai`, `ChatOpenAI` → `build_agent`)
and openai 3.66.0's client on httpx2: `POST <base_url>/chat/completions`, **not streamed**. Checked byte for byte
against browser-use's own loop (`harnesses/browser-use/1.0.12/checks/`): eight scenarios, 41 requests.

## The body

Compact JSON (`separators=(',', ':')`), raw UTF-8 (no `\u` escapes), keys in this order:

```
model, stream (false), messages, [max_completion_tokens], [reasoning_effort], tool_choice, tools
```

- `max_completion_tokens` only on side calls that set it (the compaction summary: 12000); never on agent requests.
- `reasoning_effort` only when `ChatOpenAI(…, reasoning_effort=…)` sets it: `build_agent` never sends one to an
  OpenAI-compatible chat backend on its own (`loop.py` "OpenAI-compatible chat backends: never (pass
  ChatOpenAI(reasoning_effort=...) to send it)"); `Agent(reasoning=…)` doesn't reach it. Side calls send `low`
  (compaction, the separate judge) or the run's own value (the judge's cached turn).
- `tool_choice`: `"auto"`; `"required"` on the delivery-only turn and the separate judge.
- `tools`: `python`, `finish_from_repl`, `finish` (`tools-1.0.12.json`): `{"type":"function","function":{"name",
  "description","parameters"}}`, no `strict`. The delivery-only turn offers only `finish_from_repl`, `finish`.
- No `temperature`, `top_p`, `parallel_tool_calls`, `stream_options`, `user`, `metadata`.

Headers: openai 3.66.0's under Pydantic AI (`user-agent: pydantic-ai/2.66.0`, `x-stainless-lang`, `-package-version`
3.66.0, `-os`, `-arch`, `-runtime` CPython, `-runtime-version`, `-async`, `-retry-count`, `-read-timeout`).
`x-stainless-read-timeout` is the request's own timeout, `min(wait, time left in the run)`: it depends on the clock.

## Context

`[system: prompt] [system: workspace] [user: task]` then the history (`example-request-1.0.12.json` is a first
request). History, as Pydantic AI maps its `ModelRequest`/`ModelResponse` parts:

- **assistant**: `{"role":"assistant", [thinking field], "content": text|null, "tool_calls": [...]}`. Texts of one
  response joined with "\n\n"; `content: null` without text; a response with neither text nor calls is left out.
  Thinking goes back in the field it came in (`reasoning`, else `reasoning_content`), before `content`.
  **Backfill**: when the request's assistant messages carry exactly one thinking field name, each tool-calling
  assistant message after the last user message that lacks it gets that field as `""`, **at the end of the message**
  (`openai_chat_send_back_thinking_parts: 'auto'`).
- **tool_calls**: `{"id","type":"function","function":{"name","arguments"}}`, the provider's id kept; `arguments`
  rewritten by Pydantic, not the model's text: `pydantic_core.to_json(args_as_dict())` (compact, raw UTF-8, Python
  float forms: decimal for exponents −5..15, integral floats with `.0`, else `1.5e+16`; inf/nan → null). `{}` for no
  arguments; `{"INVALID_JSON": <raw>}` for text that isn't a JSON object.
- **tool**: `{"role":"tool","tool_call_id","content"}`; `content` is the tool's return serialized: `python` returns a
  list (a JSON list of one string), output tools return a plain string ("Final result processed."), errors
  `{"error": msg}` or `{"error": [<validation errors>]}`, retry prompts as the text Pydantic AI builds.
- **user**: the task; `DELIVER_NOW` (a plain string) when the delivery turn begins; the judge's cached ask as a
  content-part list `[{"text": …, "type": "text"}]`; retry feedback for a text reply (`tool-results.md`).

Images never go into the history with `use_vision=False`: a cell that captured a screenshot gets a text note instead
(`tool-results.md`).

## The turn loop

Pydantic AI's `Agent.run` with browser-use's capabilities:

1. A request; the reply's calls run **in order** (`python` is `sequential`), under the "graceful" end strategy
   (`tool-results.md`).
2. **The step budget.** `BrowserLoop` counts requests (`run_step`). After the tool calls of the request where
   `run_step >= max_steps` (or when the time budget, `timeout` less a delivery reserve, runs out) it queues
   `DELIVER_NOW` as a user message after the tool results; from then on the run is *finalizing*: tools narrowed to
   the two output tools, `tool_choice: "required"`, and a `python` call is answered `NOT_RUN` (not run). Pydantic
   AI's `request_limit` is `max_steps + 1`: the delivery request is the last one.
3. **A text reply.** `<tool_call>` markup in text is not run: the reply is kept and answered with retry feedback
   (the delivery repair, once), then the run is finalizing. A placeholder answer gets the delivery repair once. Any
   other text ends the run with that text as the result.
4. **The end:** a valid `finish`/`finish_from_repl` (status `completed`); the request limit; the time budget; an
   error.
5. After the run: the judge (`side-calls.md`); compaction may come before any request (`compaction.md`).

## Retries

The openai client's own 2 retries (`max_retries=2`, backoff) on HTTP errors; browser-use's `on_model_request_error`
retries a transient failure once more per run only where the SDK didn't (a failure inside an HTTP 200). A request
that hits Pydantic AI's per-request timeout becomes a `ModelRetry` ("The model request got no answer within … s.").
