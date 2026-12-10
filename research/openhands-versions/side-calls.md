# OpenHands SDK 1.64.1: every other request

Sources: `openhands-sdk/openhands/sdk/llm/llm.py`, `llm/utils/model_info.py`, `llm/utils/runtime_metadata.py`,
`context/condenser/llm_summarizing_condenser.py`, `security/llm_analyzer.py`, `observability/`, LiteLLM 1.108.18.
Observed: every scenario's `blocked.jsonl` (`README.md`, Drivers).

## 1. To the model endpoint: nothing but the steps

Under Harbor's `openhands-sdk` adapter the endpoint sees only the main requests:

- **No probes:** `/v1/model/info` is asked only for `litellm_proxy/…` models; provider runtime metadata only for
  OpenRouter. `openai/kit.glm-5.3-flash` gets neither.
- **No titles:** conversation titles are an agent-server feature (`openhands-agent-server`), not run here.
- **No condenser requests:** the runner sets no condenser (§3).
- **No security-analyzer requests:** the `LLMSecurityAnalyzer` reads the `security_risk` argument the model already
  filled in; no analyzer is set, and none makes its own request. (`GraySwan` and `ToolShield` analyzers call external
  services; not used.)
- **No critic:** `critic=None` (the API critic would call a service).
- Retries re-send the identical body (`request-assembly.md` §6).

## 2. To other hosts

| Request | When | From |
|---|---|---|
| `GET https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json` (httpx, 5 s timeout), **two or three times** per run | at `import litellm`, again during startup, and in two scenarios (`condense`, `retry`) a third time; its trigger was not traced (all refused offline; LiteLLM falls back to its bundled copy) | LiteLLM |
| Laminar (`lmnr`) tracing | only with `LMNR_PROJECT_API_KEY` set (Harbor sets none) | SDK observability |

Nothing else was attempted in any scenario (the strace log shows only refused `nscd` socket lookups from bash and `ls`).

## 3. The condenser's request (OpenHands's default agent; not under Harbor)

For reference, because OpenHands's own default agent (`get_default_agent`, the CLI and agent server) uses
`LLMSummarizingCondenser(llm=llm.model_copy(update={"usage_id": "condenser"}), max_size=80, keep_first=4)`
(`compaction.md`). Scenario `condense` (max_size 10, keep_first 2) captured it:

```json
{"model":"kit.glm-5.3-flash","messages":[{"content":[{"type":"text","text":"<summarizing_system.j2>"}],"role":"system"},{"content":[{"type":"text","text":"<EVENT>\n…\n</EVENT>\n\n…\n\nNow summarize the events using the rules above."}],"role":"user"}],"max_completion_tokens":16384,"prompt_cache_key":"<same conversation uuid>"}
```

No tools, not streamed, same `prompt_cache_key` as the conversation. Full text in `example-request-1.64.1.json`
(`condensation_request`).
