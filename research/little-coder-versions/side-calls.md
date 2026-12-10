# little-coder 1.20.0: side calls

No model call besides the agent's in a Terminal-Bench run (no title, no summary, no sub-coder). Two HTTP probes at
startup, from **llama-cpp-provider**, before the first request:

| Seq | Request | Answer here | Purpose |
|---|---|---|---|
| 1 | `GET <base>/props` (no `/v1`) | 401 | llama.cpp's server properties: the real context size (`n_ctx`) |
| 2 | `GET <base>/v1/models` | 401 | the model list, for a context length |

Both send `Authorization: Bearer <key>` where the key is little-coder's own `resolveApiKey`: `env[configured] ??
configured`. With `models.json`'s `"apiKey": "$LLAMACPP_API_KEY"` that is the literal string `$LLAMACPP_API_KEY`
(the env has no variable of that name), so the proxy answers 401 and the declared 32768 window stays. pi-ai's chat
requests resolve `$VAR` themselves and authenticate.

Had a probe succeeded, the window would have come from the proxy's answer (OpenRouter lists GLM-5.3-flash's own
context length), which changes `max_completion_tokens`' clamp and every compaction threshold. The recordings keep
both GETs; the replay skips them ("not compared"). The choice of key form is the user's (run README, "For the user").
