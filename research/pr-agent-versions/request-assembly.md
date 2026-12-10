# PR-Agent 0.51.0: the request on the wire

`LiteLLMAIHandler.chat_completion` → `litellm.acompletion` → the OpenAI provider → `AsyncOpenAI.chat.completions
.with_raw_response.create`, not streamed, to `<api_base>/chat/completions`.

Body (`example-review-request-0.51.0.json`), compact JSON with raw UTF-8 (`separators=(",",":")`,
`ensure_ascii=False`), keys in this order:

    {"model":"z-ai/glm-5.3-flash","messages":[{"role":"system","content":…},{"role":"user","content":…}],
     "temperature":0.2,"reasoning_effort":"high"}

`reasoning_effort` is added because the model is listed in `config.additional_reasoning_effort_models` (LiteLLM
doesn't know it). Headers (`example-headers-0.51.0.json`): the OpenAI SDK's (`user-agent: AsyncOpenAI/Python 3.62.0`,
the `x-stainless-*` set, `x-stainless-read-timeout: 120.0`, `x-stainless-retry-count: 0`); LiteLLM sets the SDK's
own retries to 0.

**Resends** (`_chat_completion_with_retry`, tenacity), the same body each time:
- 429, 5xx, a broken connection: up to `num_retries` 4 more, waiting for Retry-After (≤ 30 s) or backing off;
- another API error (a timeout, no choices, empty content with `finish_reason` other than `length`, 404): one more
  try (MODEL_RETRIES 2; `retry_same_model_on_timeout` true);
- 400/401/403/422, empty content with `finish_reason: length`: never.
With no fallback model (`fallback_models = []` here) a command that still fails, or whose reply isn't valid YAML
(review, describe), ends without another request. `harnesses/pr-agent/0.51.0/wire.py` ports the policy.
