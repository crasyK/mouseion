# STORM 1.1.1: request assembly

Path: `LitellmModel.__call__` builds `dict(model, messages=[{"role":"user","content":prompt}], **kwargs)` with the
LM's kwargs (`temperature`, `max_tokens`, `api_key`, `top_p`, `api_base`) and the call's (an extension's `n`,
`temperature`, `max_tokens`), `ujson.dumps` it as the cache key, and calls `litellm.completion(**kwargs)`; LiteLLM's
OpenAI provider calls the OpenAI SDK 1.109.1's sync client (`chat.completions.create`), not streamed.

Body (`example-request-1.1.1.json`), keys in the SDK's order, compact JSON, raw UTF-8 (httpx 0.28):

```
{"messages":[{"role":"user","content":PROMPT}],"model":"z-ai/glm-5.3-flash","max_tokens":N,"temperature":1.0,"top_p":0.9}
```

An extension (`example-extension-request-1.1.1.json`) adds `n` and lowers the temperature:
`…,"max_tokens":N2,"n":1,"temperature":0.0,"top_p":0.9}`. The `openai/` prefix of the model is LiteLLM's routing
and is dropped. No `reasoning_effort`, no `seed`, no `stream`, no `user`, no tools.

`max_tokens` per role: the run uses the example script's 500/500/400/700/4000 (conv_simulator, question_asker,
outline_gen, article_gen, article_polish) times eight, 4000/4000/3200/5600/32000, because the recording model
reasons before it answers and STORM sends no reasoning setting (README of the run, "For the user").

Headers (`example-headers-1.1.1.json`): `User-Agent: OpenAI/Python 1.109.1`, the `X-Stainless-*` set with
`X-Stainless-Async: false`, `X-Stainless-Runtime-Version: 3.11.15`, `x-stainless-read-timeout: 600.0`,
`x-stainless-retry-count: <n>`.

Resends: the SDK's (max_retries 2; LiteLLM passes none of its own): 408, 409, 429, 5xx, a broken connection or the
600 s read timeout → the same body again with `x-stainless-retry-count` 1, then 2; then the call raises. Checked:
scenarios `resend` (a 500 and a 429, each resent once) and `resends-used-up` (502 three times: STORM's expert says
sorry). Where a failure raises outside `answer_question`, the stage's other threads run to their end and then
`STORMWikiRunner.run` raises.
