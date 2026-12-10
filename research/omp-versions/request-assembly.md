# omp 19.2.1: the Chat Completions request (custom `openai-completions` provider)

Sources: `packages/ai/src/providers/openai-completions.ts` (`buildParams` ~2246, `convertMessages` ~2589,
`convertTools` ~3144, `serializeToolArguments` 576), `providers/openai-shared.ts` (`resolveOpenAIOutputTokenParam`
719), `utils/tool-call-arguments.ts`, `packages/agent/src/output-budget.ts`, `packages/catalog/src/compat/*` (the
compat cascade). Every rule below was seen in the captures unless marked [source]; `example-request-19.2.1.json` has
the bodies (`s1` requests 1 and 3, `s2` request 4, the title side call, the handoff request and the request after it).

## The provider as our wrapper configures it

`~/.omp/agent/models.yml` (or `$PI_CODING_AGENT_DIR/models.yml`; a `models.json` there is migrated to YAML):

```yaml
providers:
  kit:
    baseUrl: http://<proxy>/r/<trial>/v1
    api: openai-completions
    apiKey: MOUSEION_PROXY_KEY        # an env var name or a literal
    models:
      - id: kit.glm-5.3-flash
        name: kit.glm-5.3-flash
        reasoning: true
        contextWindow: 200000
        maxTokens: 16384
```

and `config.yml` `modelRoles: {default: kit/kit.glm-5.3-flash}` (or `--model kit/kit.glm-5.3-flash`). The compat
flags come from the catalog cascade (`packages/catalog/src/compat/rules.json`): for an unknown host they resolve to
`store: false` sent, usage in streaming, `max_completion_tokens`, no developer role, one system message, no `strict`,
`reasoning_effort` as the effort.

## Headers

```text
Accept: text/event-stream
Authorization: Bearer <key>
Content-Type: application/json
User-Agent: omp/19.2.1
x-session-id: <see below>
Connection: keep-alive
Host: …
Accept-Encoding: gzip, deflate, br, zstd
Content-Length: …
```

No `X-Stainless-*` (pi 1.5.2 had the OpenAI SDK's). `x-session-id` (re-checked in runs `s2`, `s3`, `s5`):

| Request | Value |
|---|---|
| main loop, retries, injections | the session id, a UUIDv7 (it also names the session file) |
| handoff (blocking or speculative) | `<session id>:side:<16 hex>`, a new suffix per request |
| title and card | a **second** UUIDv7, made once per session for title requests (`#resolveTitleProviderSessionId`) |

## Body

Keys in the order sent (main request): `model`, `messages`, `stream: true`, `stream_options: {"include_usage": true}`,
`store: false`, `tools`, [`tool_choice`], `max_completion_tokens`, `reasoning_effort`. Compact JSON, no spaces.

- `temperature`/`top_p`/… only when a caller sets them: the main loop does not; the **title** request sends
  `temperature: 0` after `store` (and no `tools`).
- `tool_choice`: absent on main requests; `"none"` on the handoff (compaction) request.
- `reasoning_effort`: the `--thinking` level (`high` → `"high"`); the title request sends `"minimal"`.
- Not sent: `prompt_cache_key`, `parallel_tool_calls`, `seed`, `user`, `metadata`, `strict`, `service_tier` (custom host).

### `max_completion_tokens`

`min(requested, model.maxTokens, provider clamp)` where `requested` = `model.maxTokens` fitted by
`fitOutputTokensToContextWindow` (`packages/agent/src/output-budget.ts`) [source]: prompt size = the newest
trustworthy assistant usage plus a **local tokenizer count** of later messages (+1/10 margin, +16 per message), or the
whole context counted locally when no turn anchors; if `prompt + maxTokens` exceeds the window, the cap becomes
`window − prompt − 64` (floor 1024). With a 200k window and 16384 it is 16384 until the prompt passes ~183k. Seen:
16384 on every main request; **5,499** on the handoff request at window 64000 after a reported 58,040.
The title request: 1024.

## Messages

- **System:** one `{"role":"system","content":…}` (blocks joined with `\n\n`; `prompt-assembly.md`).
- **User:** `{"role":"user","content":[{"type":"text","text":…}, …]}`. The first user message has two parts: the
  date/cwd `<system-reminder>` and the task. Injected user turns (`<system-injection>` retries) are single-part
  user messages; two in a row are **not merged** (`s4`).
- **Assistant:** `{"role":"assistant","content":<text or "">,"reasoning_content":<thinking>,"tool_calls":[…]}`; keys in
  that order. `content` is `""` (not `null`) for a turn with only calls or only reasoning. Reasoning goes back on
  **every** assistant turn under the field name it streamed in (stored as `thinkingSignature: "reasoning_content"`;
  pi's rule). A reply with neither text nor calls nor reasoning: [source] dropped.
- **Tool call:** `{"id":<provider id, unchanged>,"type":"function","function":{"name","arguments"}}`.
- **Tool result:** `{"role":"tool","content":<text>,"tool_call_id":<id>}`, one per call, in call order.

### Argument text of earlier calls

`serializeToolArguments(parsedArguments)`: `JSON.stringify` of the parsed object, model's key order, whitespace
normalised (`{"command": "x"}` → `{"command":"x"}`) = Fausth's `model_order`. Malformed JSON goes through
`parseJsonWithRepair` first (`@oh-my-pi/pi-utils`): a repairable text runs with the repaired object and is sent back
as that object re-serialised; an unrepairable one is stored as the diagnostic

```json
{"__parseError":"Expected ',' or '}' in object","__rawJson":"{\"path\": \"a.txt\""}
```

(`invalidToolCallArguments`; raw text cut at 512 chars + `… [truncated N chars]`) and **sent back as the arguments**
(`s2`, `call_q2`). Neither pi's `{}` nor any Fausth form.

## Stream reading

pi-ai's lineage (`streamOpenAICompletionsOnce`): `reasoning_content` / `reasoning` / `reasoning_text` /
`reasoning_details` deltas, content deltas, tool-call deltas merged by `index` (with a structural merge of streamed
argument fragments, `mergeStreamingArgumentValues`), the usage chunk (`parseChunkUsage`), finish reasons mapped
(`length` → `length`, `tool_calls` → `toolUse`); repetition stops detected (`detectRepetitionStop`). DeepSeek special
tokens stripped from text. Not exercised beyond KIT-style chunks.

## Retries

- **HTTP / provider errors:** `retry.enabled`, `retry.maxRetries` 10, `retry.baseDelayMs` 500, max 300 s, with model
  fallback chains (none configured). The re-sent request is the same body [source: `packages/ai/src/auth-retry.ts`,
  `oneshot-retry.ts`; `docs/non-compaction-retry-policy.md`].
- **Bad replies** (`side-calls.md` §2): empty stop, reasoning-only `length` stop, unexpected stop, loops: a
  `<system-injection>` user message is appended and the request goes again (the reply is kept, except a `length` cut
  with only reasoning, which is dropped).
- **Out-of-credit** errors fail at once (changelog 18.16.0).

## Caching hints

None for a custom host: no `prompt_cache_key`, no `cache_control` (only for OpenRouter/Anthropic-family routes,
`maybeAddAnthropicCacheControl`). `providers.cacheWarming: idle` needs a known prompt-cache TTL, which a custom model
has none of [source: `session/cache-warmer.ts`], so it sends nothing; no warm request was seen in any capture.
