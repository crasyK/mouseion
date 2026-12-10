# little-coder 1.20.0: request assembly

pi-ai 0.83 (`api/openai-completions.js`, `api/simple-options.js`, `utils/estimate.js`) through the OpenAI JS SDK
6.26.0, `POST <LLAMACPP_BASE_URL>/chat/completions`, streamed. The provider is little-coder's `llamacpp`
(`models.json`: `api: openai-completions`, `reasoning: true`, `contextWindow: 32768`, `maxTokens: 4096`).

## Body, in key order

```
model, messages, stream: true, stream_options: {include_usage: true}, store: false,
max_completion_tokens, tools, reasoning_effort: "medium", temperature: 0.3
```

- `reasoning_effort`: pi's default thinking level (`medium`); the adapter sets none.
- `temperature`: benchmark-profiles' `terminal_bench` override.
- `tools`: `{type: "function", function: {name, description, parameters, strict: false}}` each
  (`tools-1.20.0.json`); the TB-mode descriptions of shell-session.
- `max_completion_tokens = min(4096, max(1, 32768 − estimate − 4096))` (pi's `clampMaxTokensToContext`). The
  estimate: the usage total of the last assistant message that is neither aborted nor an error and has a total > 0,
  plus `ceil(chars/4)` of every later message; with no such usage yet, every message plus the system prompt and the
  tools' JSON, each `ceil(chars/4)`. Aborted replies (thinking-budget) stay in pi's messages and count. In the
  recordings the clamp never bit (largest prompt 13039 tokens): every request asked for 4096.

## Messages

- `developer`: the system prompt (`prompt-assembly.md`).
- `user`: content as a list of text parts (`[{type: "text", text}]`), also for custom messages and steers.
- `assistant`: `content` the text when its trim is non-empty, else `null`; the reasoning under the field it
  streamed in (`reasoning` for OpenRouter's GLM); `tool_calls` with the model's argument text re-serialised
  (`JSON.stringify` of the parsed arguments). An assistant message with neither content nor calls is dropped.
  `reasoning_details`: only `reasoning.encrypted` entries matched to a call id are kept (as each call's
  `thoughtSignature`) and sent after `tool_calls`; GLM through OpenRouter sent none in these recordings.
- `tool`: `{role, content, tool_call_id}`; an empty result becomes `"(no tool output)"`.

An example (the first and third request of regex-log): `example-requests-1.20.0.json`.

## Headers

`Accept: application/json`, `User-Agent: OpenAI/JS 6.26.0`, the `X-Stainless-*` set (retry count 0, timeout 300,
node v22.23.1), `content-type`. The proxy strips the authorization header from the recording.
