# Prime Agent 0.10.5: the Chat Completions request (custom `openai-completions` provider)

Sources: `crates/pa-ai/src/providers/openai_completions/{params.rs, convert.rs, mod.rs, stream.rs}` (ports of pi-ai's
`openai-completions.ts`), `pa-ai/src/providers/simple_options.rs` (max tokens, reasoning), `pa-core/src/models/custom.rs`
(`models.json`), `pa-core/src/session_engine/provider_retry.rs`. Seen in the captures unless marked [source];
`example-request-0.10.5.json` has the bodies.

## The provider as our wrapper configures it

`~/.prime/agent/models.json` — **pi's schema** (`ProviderConfig`: `name, baseUrl, apiKey, api, headers, compat,
authHeader, models, modelOverrides`; `ModelDefinition`: `id, name, api, baseUrl, reasoning, thinkingLevelMap, input,
cost, contextWindow, maxTokens, headers, compat`):

```json
{"providers": {"kit": {"baseUrl": "http://<proxy>/r/<trial>/v1", "api": "openai-completions",
  "apiKey": "MOUSEION_PROXY_KEY",
  "models": [{"id": "kit.glm-5.3-flash", "name": "kit.glm-5.3-flash", "reasoning": true,
              "contextWindow": 200000, "maxTokens": 16384}]}}}
```

`apiKey` names an environment variable (or is a literal). The user's `models.json` takes precedence over the model
catalog (`pa-models`: bundled snapshot, last-good cache, hourly refresh; `PI_OFFLINE` stops the fetch).

## Headers

```text
authorization: Bearer <key>
idempotency-key: <32 hex, new per request>
x-acp-model-request-id: <the same 32 hex>
x-pi-session-id: <session id, UUIDv7>
content-type: application/json
accept: */*
accept-encoding: gzip
host: …
content-length: …
```

Lowercase, no `User-Agent`. **The first three after `authorization` come in a different order in different runs**
(`p1`: idempotency, acp, session; `s1`: acp, session, idempotency; `p3`: acp, idempotency, session): they come from a
`HashMap` with a per-process random seed. Within one process the order is stable. The side calls (summary, review,
refine) carry the same headers with the same session id.

## Body

Keys in the order sent: `model, messages, stream: true, stream_options: {"include_usage": true}, store: false,
max_completion_tokens, tools, reasoning_effort` (= pi-ai 1.5.2). Compact JSON.

- `max_completion_tokens`: the configured `maxTokens` unchanged (16384 on every main request, also at 159 KB of
  context in `s5`); **no context clamp** (pi-ai ≥ 1.5.1 clamps by a chars/3.5 estimate). A catalog model without a
  configured value gets min(maxTokens, 32000) [source: `REQUEST_MAX_TOKENS_CAP`].
- `reasoning_effort`: the `--thinking` level through the model's `thinkingLevelMap` (`high` → `"high"`); absent at
  `off`. The side calls send **no** `reasoning_effort`.
- `tools`: `[{"type":"function","function":{"name":"python_repl","description":…,"parameters":…,"strict":false}}]`
  (pi 1.5.2 sends no `strict`).
- Not sent for a custom host: `prompt_cache_key` (only api.openai.com), `temperature`, `tool_choice`, `parallel_tool_calls`.
- Side calls: `model, messages, stream, stream_options, store, max_completion_tokens` (summary 8192, review 4096,
  refine 16384); no `tools`.

## Messages

- **System:** `{"role":"developer","content":<prompt>}` — `developer` because `model.reasoning` and
  `compat.supportsDeveloperRole` defaults to true for a host that isn't on the non-standard list
  (`openai_completions/mod.rs` `detect_compat`); `"compat": {"supportsDeveloperRole": false}` in `models.json` gives
  `system` (pi's rule; our pi wrapper sets it). The side calls (summary, review, refine) use `developer` too, with
  their own prompts; their user message is a list of text parts for the summary and a plain **string** for the review
  and refine requests (`s6`).
- **User:** `{"role":"user","content":[{"type":"text","text":…}]}`; two before the first reply (digest, task).
- **Assistant:** `{"role":"assistant","content":<text or null>,"reasoning_content":<thinking>,"tool_calls":[…]}`;
  `content: null` for a call-only turn (= pi); reasoning under the field it streamed in.
- **Tool call:** `{"id":<provider id, unchanged>,"type":"function","function":{"name","arguments"}}`.
- **Tool result:** `{"role":"tool","content":<text>,"tool_call_id":<id>}`, in call order.

### Argument text of earlier calls

`JSON` of the parsed arguments in the model's key order, whitespace normalised (`{"code": "x"}` → `{"code":"x"}`):
Fausth's `model_order`. Malformed JSON is **repaired** by the streaming partial-JSON parser (`utils_inner/json_parse.rs`)
and the repaired object runs and is sent back (`{"code": "print(1)"` → `{"code":"print(1)"}`; run `s2`). A value of the
wrong type stays as sent in the argument text (`{"code":5}`) and is coerced for the call.

## Stream reading

pi-ai's rules, ported: `reasoning_content` / `reasoning` / `reasoning_text` deltas, content deltas, tool-call deltas
merged by `index`, the usage chunk, finish reasons. A reply with only reasoning and `stop` ends the run (`s4`); no
retry nudge (= pi).

## Retries

Provider errors: 3 retries, base 2000 ms, max 60 s per delay (`DEFAULT_PROVIDER_RETRY_POLICY`), the same body re-sent
(whether a retry keeps the `idempotency-key` was not established; not provoked). A provider overflow
error ("context too long", HTTP 413) triggers one compact-and-retry (`compaction.md`).
