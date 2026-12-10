# Request assembly (9ef5fd0)

**Endpoint and the client swap.** DR Tulu's evaluation client talks to its own vLLM server through prime-rl's
`TrainClientConfig`: the renderer `qwen3.5` turns messages into token ids and posts them to
`/inference/v1/generate`. OpenRouter has no such endpoint. Our launcher (`wrapper.md`) passes the same base URL and
key variable to prime-rl's `EvalClientConfig` instead; prime-rl's `LegacyEnvServer._v0_client` then builds Verifiers'
Chat Completions client (`openai_chat_completions`): a non-streaming `POST <model-url>/v1/chat/completions` through
the OpenAI SDK's `AsyncOpenAI` (`max_retries` 10, timeout 3600 s). Everything else (the environment, the loop, the
budgets, the retries of a failed rollout) is DR Tulu's own code, unchanged.

**Body** (compact JSON, non-ASCII kept), keys in this order:
`model, messages, temperature, top_p, max_completion_tokens, presence_penalty, repetition_penalty, top_k, min_p, tools`.
Sampling from `configs/browsecomp-plus.json`: temperature 1.0, top_p 0.95, max_completion_tokens 32768,
presence_penalty 1.5, repetition_penalty 1.0, top_k 20, min_p 0.0. No `reasoning_effort` and no `stream`.

**Messages:** `{"role":"system","content"}`, `{"role":"user","content"}`; an assistant message is
`{"role":"assistant","content": <text or null>, "tool_calls": [{"type":"function","id","function":{"name","arguments"}}] or null, "reasoning_content": <the reply's reasoning or null>}`
(the arguments as the model sent them); a tool message `{"role":"tool","tool_call_id","content"}`. Reasoning goes
back on every assistant message (`reasoning_content`).

**Reading the answer** (Verifiers' `from_native_response`): `choices[0].message` content, tool calls, reasoning from
`reasoning_content`, `reasoning` or `reasoning_details`; usage's `completion_tokens` feeds the output-token budget.
An answer without choices or with an empty message raises (`EmptyModelResponseError`), which fails the rollout.

**Headers** (`example-headers-9ef5fd0.json`): `AsyncOpenAI/Python 2.54.0`, the Stainless headers,
`x-stainless-read-timeout: 3600.0`, `x-stainless-retry-count`. Authorization is the placeholder key (the forwarder
replaces it).

**Retries.** The SDK sends a request again on no answer, 408, 409, 429 or ≥ 500, up to 10 times. A 400 with a
context-length message is Verifiers' `OverlongPromptError`: the rollout ends (`prompt_too_long`) without an error.
Any other failure fails the rollout, and `generate.py` runs it again from the start (3 attempts in all).

**max_tokens.** 32,768 per request (the config); ODR's 10,000 ran out on reasoning, this one didn't in our run.
