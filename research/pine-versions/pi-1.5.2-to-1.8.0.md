# pi 1.5.2 → 1.8.0: the model-facing layer under pine 0.85.0

Research for Mouseion's pine entry. pine 0.85.0 embeds pi's packages at 1.8.0 (`@earendil-works/pi-ai`,
`pi-agent-core`, `pi-coding-agent`, `pi-schema`, all 1.8.0; `openai` 7.59.0) as an SDK (`createAgentSession`, its
own system prompt and tools, a custom `openai-completions` provider from `pine model add NAME URL`). Mouseion's pi
entry is 1.5.2 (`research/pi-versions/`, `harnesses/pi/1.5.2/`). This note says what changed between the two in the
layer that shapes the bytes sent to the model, and what carries over. Done 2026-12-09 from source; nothing was
installed or run, no endpoint was called.

## Sources

Repo https://github.com/earendil-works/pi (monorepo), shallow clones per tag:

| Tag | Commit | Date |
|---|---|---|
| `v1.5.2` | `b4afdddf44e059c67ccf5097e5317d913521b470` | 2026-11-10 |
| `v1.6.0` | `faac585884ae2c013a6b1400f3e9e77f10b34bac` | 2026-11-20 |
| `v1.7.0` | `fb0fe823539f6d04850f6e34748c01f01f212e1f` | 2026-11-27 |
| `v1.8.0` | `867444aa64f64a5dd69efe74a620530fa5fd37ea` | 2026-12-03 |

(1.6.1 of 2026-11-25 exists in the changelogs; its tag was not cloned, entries are attributed by changelog.)

npm tarballs (`npm pack --ignore-scripts`, sha256):

| Package | sha256 |
|---|---|
| `@earendil-works/pi-ai@1.8.0` | `5f8b002ff0e38fd7b6d4637c4bc0660ba5d0b833502013263827fd9f408ebcbc` |
| `@earendil-works/pi-agent-core@1.8.0` | `ad02103f436a48f718395352907a3512e95b74127d07d6b672d9912d9b65ed2c` |
| `@earendil-works/pi-coding-agent@1.8.0` | `32b0ba6dc151a4ca3ef46384e7a62835df5a785f74f81ba0cf11d7be2a5db6bc` |
| `@earendil-works/pi-schema@1.8.0` | `363b10b5a2214f5714991e73970ad524417f330a979597f87b87500acf914807` |
| `openai@7.59.0` | `7f1deacae8d17efc9c02622b032851c7e28e148b62b1da7747eb8b426ea4dba9` |

**Published dist = tag.** Every `dist/**/*.js.map` (bundle excluded) carries `sourcesContent`; each was compared
with the file at `v1.8.0`: pi-ai 221 of 221 sources identical, pi-agent-core 6/6, pi-coding-agent 265/265,
pi-schema 43/43, none missing. The packages pin each other exactly (`pi-coding-agent` → `pi-ai`, `pi-agent-core`,
`pi-schema` `1.8.0`; `pi-ai` → `openai` `7.59.0`). Spot checks in the dist: `supportsDeveloperRole: isOpenAI`,
`reasoning_opaque`, `PI_AI_VERSION = "1.8.0"`, the summarisation system prompt.

Files read (paths from the repo root): `packages/ai/src/api/openai-completions.ts`, `api/openai-completions-reasoning.ts`
(new in 1.7.0), `api/simple-options.ts`, `api/transform-messages.ts`, `api/constrained-sampling.ts`,
`providers/compat-schema.ts`, `providers/model-schema.ts`, `models.ts`, `types.ts`, `utils/{estimate,validation,json-parse,identity,retry,provider-retry,overflow,version}.ts`;
`packages/agent/src/agent-loop.ts`; `packages/schema/`; `packages/coding-agent/src/core/{sdk,agent-session,agent-session-runtime,agent-session-services,client-identity,config,messages,session-manager,settings-defaults,settings-manager,settings-schema,system-prompt,resource-loader,provider-composer,model-runtime}.ts`,
`core/compaction/*`, `core/tools/{bash,read,truncate,output-accumulator}.ts`; the three `CHANGELOG.md` (ai, agent,
coding-agent) from 1.5.2 to 1.8.0. License unchanged: MIT, "Copyright (c) 2025 Mario Zechner".

**Byte-identical between v1.5.2 and v1.8.0** (`diff -q`): `ai/src/api/simple-options.ts` (clampMaxTokensToContext),
`api/transform-messages.ts`, `api/openai-prompt-cache.ts`, `utils/estimate.ts`, `utils/validation.ts`,
`utils/json-parse.ts`, `utils/identity.ts`; all of `packages/schema/src` (only `package.json` version and an empty
changelog heading per release); `agent/src/agent.ts`, `agent/src/types.ts`; `coding-agent/src/core/compaction/utils.ts`
and `index.ts`; `core/system-prompt.ts`. `models.ts` changed only in `createProvider` caching and image pricing
(`clampThinkingLevel` unchanged).

## What changed, part by part (custom `openai-completions` host, not api.openai.com)

| Part | 1.5.2 → 1.8.0 | Effect on a copy |
|---|---|---|
| Body keys and order | Unchanged: `model, messages, stream, stream_options{include_usage}, store:false, max_completion_tokens, [temperature], [tools], [tool_choice], reasoning_effort, samplingParams` (`openai-completions.ts:719ff`, `buildParams`). Only change in `buildParams`: the `ant-ling` branch removed (1.7.0; `thinkingFormat:"ant-ling"` is now an alias of `deepseek`, `getCompat` ~l.1663). | none |
| Max tokens | Unchanged: `simple-options.ts` and `estimate.ts` byte-identical; margin `max(4096, ceil(0.15·input))`, at least 32768 of room when the window allows; field `max_completion_tokens` (`maxTokensField` default). Custom-model defaults unchanged: `contextWindow` 128000, `maxTokens` 16384 (`provider-composer.ts:246–247`). | none; `clampMaxTokens` in wire.ts holds |
| Reasoning mapping | Unchanged: `reasoning_effort = thinkingLevelMap[level] ?? level` (l.889), `clampThinkingLevel` unchanged; `thinkingFormat` default for an unknown host `openai`. The `thinkingLevelMap` description now says xhigh/max are opt-in (docs only, 1.6.1). | none |
| Reasoning replay | Refactored into `openai-completions-reasoning.ts` (1.7.0) with three stored kinds: `field` (the field name as before), `details` (OpenRouter `reasoning_details`), `opaque` (GitHub Copilot `reasoning_opaque`, new: replayed as `reasoning_opaque` next to the text). `resolveReasoningReplay` (~l.1403): details first, then legacy tool-call details, then the **last** opaque, then the field of the first thinking block with text. For a host that streams only `reasoning_content`/`reasoning`/`reasoning_text` the result is unchanged: same field order when reading deltas (`reasoning_content, reasoning, reasoning_text`), text of non-blank thinking blocks joined with `"\n"`, sent under the streamed field name. 1.8.0: signature-only `reasoning.text` deltas kept and details with different `index` no longer merged (#9534, #12615; OpenRouter/Bifrost only). | none for vLLM-style hosts; a host that streams `reasoning_opaque` or `reasoning_details` would add keys a copy lacks |
| System role | `detectCompat` (~l.1584): `supportsDeveloperRole: isOpenAI` (provider `openai` or baseUrl contains `api.openai.com`); 1.5.2 had `!isNonStandard && !isOpenRouter` (true for an unknown host). Since 1.6.0 (#10741) an unknown host gets `{"role":"system"}` even with `model.reasoning` true. Override still `compat.supportsDeveloperRole`. | Matches Mouseion's pi recordings, which forced `supportsDeveloperRole:false`; with pine's default config 1.5.2 would have sent `developer` for a reasoning model, 1.8.0 sends `system` |
| Message conversion | Unchanged otherwise: user text parts, `content: null` on tool-call-only turns (`requiresNonNullAssistantContent` default false; 1.6.1 turns it on only for some Cloudflare Workers AI models), empty assistant turns skipped, tool text joined with `"\n"`, empty or whitespace-only → `(no tool output)`, one folded system message, tool-call ids passed through. `transform-messages.ts` identical. | none |
| Tool-call argument serialisation | Unchanged: `JSON.stringify` of the parsed arguments; malformed JSON stored as `{}` with the parse error (`json-parse.ts` identical). | none |
| Tool schemas on the wire | No `strict` for a custom host (`supportsStrictMode` false). `constrained-sampling.ts` (1.6.0, #12049): a schema node without `type`/`anyOf`/`enum` cannot be strict; `strict:"prefer"` falls back to non-strict. | none with strict off |
| New/changed compat flags (openai-completions) | No new flag in the openai-completions set 1.5.2→1.8.0; changed default `supportsDeveloperRole` (above); `thinkingFormat` enum: `ant-ling` deprecated alias. New flags elsewhere: `supportsReasoningReplay` (Bedrock), `supportsStrictMode` (Google), `supportsMidConvoEffort` doc (Responses). Resolved for an unknown host at 1.8.0: `supportsStore` true (`store:false` sent), `supportsDeveloperRole` false, `supportsReasoningEffort` true, `supportsUsageInStreaming` true, `maxTokensField` `max_completion_tokens`, `supportsStrictMode` false, `thinkingFormat` `openai`, `requiresToolsWithToolHistory` false, `requiresNonNullAssistantContent` false, `requiresReasoningContentOnAssistantMessages` false, `supportsMidConvoSystemMessages` false, `sendSessionAffinityHeaders` false, no `prompt_cache_key`. | set them explicitly in pine's `models.json` anyway, so versions compare |
| Headers | `openai` SDK 7.19.0 → **7.59.0** (since 1.6.0): `X-Stainless-Package-Version: 7.59.0`; others: `Accept: application/json`, `X-Stainless-Lang: js`, `-OS`, `-Arch`, `-Runtime: node`, `-Runtime-Version`, `X-Stainless-Retry-Count: 0` (pi retries outside the SDK), `X-Stainless-Timeout: 300` (pi's default `httpIdleTimeoutMs` 300000; unchanged), `Authorization: Bearer`, `Content-Type`. `User-Agent: pi/<VERSION> (<platform>; node/<v>; <arch>)` (format unchanged since 1.4.0). `client-identity.ts`: attribution now always `PI_ATTRIBUTION` (install-telemetry setting removed, 1.6.1), but attribution headers go only to OpenRouter, NVIDIA NIM, OpenCode hosts, so none for a custom host. **Under pine**, `<VERSION>` is `pkg.version` of the `package.json` found from `config.ts`'s own directory (`findNodePackageDir`): `1.8.0` when pi-coding-agent is loaded from `node_modules`, pine's own version if pine bundles pi into its dist, `0.0.0` for a Bun binary without a `package.json` next to it; `PI_PACKAGE_DIR` overrides. | headers only; check one recorded request |
| Retries | Mechanism unchanged: agent level `retry.enabled` true, `maxRetries` 3, `baseDelayMs` 2000 doubling, capped at `maxAgentDelayMs` 60000 (`retryDelayMs`, `utils/retry.ts:198`); the failed attempt is omitted from the model's context, so the resent request is byte-identical. Provider level `maxRetries` 0 by default. **The set of retryable error texts grew** (`RETRYABLE_PROVIDER_ERROR_PATTERN`): `admission ceiling`, `^throttling error:`, `rate increased too quickly`, Cloudflare `525`, `provider … temporarily unavailable`, Anthropic `"type":"api_error"`, `upstream sse stream failed`, `connection closed`, bare `ECONNRESET/ECONNABORTED/ECONNREFUSED/ETIMEDOUT/EPIPE`, `connection reset by peer`, `websocket connection limit reached`, `provider finish_reason: error` (any openai-completions stream ending with `finish_reason:"error"` is now retried), `provider stopped with: error/malformed_response`, `returned an empty response`, `stopped before completing the response`, `ended the response before it was complete`, `connection to the provider was reset`, `reported a failure while generating the response`, `repeat the request later` (1.6.0–1.8.0). Overflow (`overflow.ts`): `request_too_large` now word-bounded; `decoded body exceeds N bytes` (OpenCode Go) counts as overflow. `onResponse` now also fires for error responses (no bytes). | only on failed requests: more of them are resent |
| Compaction | **Unchanged** on pine's path. Settings defaults (`settings-defaults.ts`): `enabled` true, `reserveTokens` 16384, `keepRecentTokens` 20000. Trigger `contextTokens > contextWindow − reserveTokens` (`shouldCompact`; agent-session `_checkCompaction` and `_compactBeforeNextAssistantResponse` unchanged); cut point (`findCutPoint`, chars/4), summary request (no tools, `max_completion_tokens` = `model.maxTokens` clamped, session's `reasoning_effort`), `serializeConversation`, the summary wrapper, and all four prompts (system, first, update, split turn) verbatim the same (`compaction/utils.ts` identical; `compaction.ts` +2 lines). The only change in `compaction.ts:337`: a `bashExecution` message with `excludeFromContext` (`!!` commands in pi's TUI) estimates 0 (1.7.0, #12513); pine's SDK prompts don't produce these. `messages.ts`: the user-bash truncation note (`[Output truncated…]`) gains a `Could not save…` variant (TUI `!` commands only). Branch summarisation (tree navigation) changed, not on pine's path. | none |
| Validation error texts | **Unchanged**: `packages/schema/src` identical, `ai/src/utils/validation.ts` identical, agent-loop texts identical (`Validation failed for tool "<name>":\n  - <path>: <message>\n\nReceived arguments:\n<JSON, 2 spaces>`; `Invalid arguments for tool "<name>": <parse error>\n\nReceived arguments:\n<raw>`; `Tool <name> not found`). | none |
| Tool-result handling (agent loop) | `agent-loop.ts` (1.6.0, #9986): an aborted signal is now checked first in `prepareToolCall` (~l.716) and the loops no longer `break` on abort, so every remaining call of an aborted batch gets an `Operation aborted` error result (1.5.2: the sequential loop stopped and later calls got none). Otherwise identical: one `tool` message per call in call order, text only. | only after aborts |
| pi's own tools (pine replaces them) | For reference: bash long-line note now `of line <startLine>` (was `<endLine>`) and `Full output: <path>` may read `Could not save the full output: <error>`; a trailing over-50KB line followed by an empty line now shows its end instead of `(no output)` (1.6.1, #12350); read drops the "[Current model does not support images…]" note (1.6.0). | only if pine reuses pi's tools |

Changelog entries of pi-agent-core 1.6.1–1.8.0 are empty or proxy-only; pi-schema's are empty. The model-facing
entries of pi-ai and pi-coding-agent are those in the table; the rest concern Anthropic, Codex/Responses, Google,
Bedrock, Copilot, OpenRouter, image and decision models, MCP, TUI and session files.

## SDK use (as pine uses it)

`createAgentSession(options)` (`coding-agent/src/core/sdk.ts:191`) at 1.8.0; the options interface is the same as in
1.5.2 (the only sdk.ts change is `getClientIdentity()` without arguments). What the embedder sets:

- **Model:** `options.model` or `modelRuntime` (`ModelRuntime.create({authPath, modelsPath})` from `agentDir`); a
  custom provider from `models.json` gets `reasoning: definition.reasoning ?? false`, `input ["text"]`, window
  128000, `maxTokens` 16384, `compat` merged from provider and model (`provider-composer.ts:234–252`). Note
  `reasoning` defaults to **false**: then no `reasoning_effort` is sent whatever the thinking level.
- **Thinking level:** `options.thinkingLevel`; else from the session, per-model setting, `defaultThinkingLevel`, else
  `DEFAULT_THINKING_LEVEL = "medium"` (`core/defaults.ts:3`), then `clampThinkingLevel`.
- **System prompt:** through the `ResourceLoader` (`systemPromptOverride`, `appendSystemPrompt`, or a `SYSTEM.md`),
  rendered by `buildSystemPromptSections` (`system-prompt.ts`, unchanged): a custom prompt replaces only the
  `preamble`; pi still appends `<addendum>`, `<project_context>` (AGENTS.md/CLAUDE.md files the loader finds),
  `<skills>` (if read or bash is active and skills exist) and always `<cwd>\n<cwd path>\n</cwd>`, then custom
  `sections`. Only an extension's `before_agent_start` returning `systemPrompt` (`forceSystemPrompt`) sends an exact
  text. Which of these pine uses decides its system message; check it in pine's source or a recording.
- **Tools:** `tools` (allowlist or `+/-` modifiers), `noTools: "all" | "builtin"`, `excludeTools`, `customTools`
  (`ToolDefinition[]`). Tool order on the wire is the active-tool order the session builds; schemas sent as given
  (no `strict`).
- **Compaction and retry:** not `createAgentSession` options; they come from the `SettingsManager`
  (`options.settingsManager`, e.g. `SettingsManager.inMemory({...})`, else `SettingsManager.create(cwd, agentDir)` reading
  `<agentDir>/settings.json` and `.pi/settings.json`): `compaction.{enabled,reserveTokens,keepRecentTokens}` (reserve
  and keep may be per model), `retry.{enabled,maxRetries,baseDelayMs,maxAgentDelayMs}`,
  `retry.provider.{maxRetries,maxRetryDelayMs,timeoutMs}`, `httpIdleTimeoutMs` (→ `X-Stainless-Timeout`).
- **Sessions:** `sessionManager` (`SessionManager.inMemory()`, `create`, `open`); `AgentSessionRuntime` for
  replacement (`/new`, `/resume`, `/fork`); 1.6.0 adds `takeUnreportedDiagnostics()`, 1.7.0 reports a bad
  `models.json` as a diagnostic. Session-file storage changed (lazy directory creation, custom dir handling); the
  model never sees it.
- **Hooks that can change bytes:** extensions' `before_provider_request` (payload), `before_provider_headers`,
  `context` (messages), `before_agent_start` (prompt). Without extensions none apply.

Fixed (not configurable by the SDK beyond `models.json` compat): the body key order, the reasoning replay rule, the
estimate and `max_completion_tokens` formula, the compaction prompts and serialisation, the summary wrapper, the
validation texts, the agent-loop error texts, the identity/User-Agent format, the retryable-error list.

## Carries over from Mouseion's pi 1.5.2 entry

- **`wire.ts`: reusable as is for the pi-ai part.** Body keys and order, `role: "system"`, user text parts,
  `content: null`, reasoning back under the streamed field (`REASONING_FIELDS` same order), `(no tool output)`,
  `clampMaxTokens`, the chars/3.5 estimate and `usageTotal` all match 1.8.0. Edits needed for pine, none for the
  version: `PI_TOOL_ORDER` and `piDeclarations` hard-code pi's four tools and their `constrainedSampling`
  (`{type:"json_schema", strict:"prefer"}`); for pine the system-message estimate must use pine's tool declarations
  as its `ToolDefinition`s carry them (with `constrainedSampling` only if pine sets it). `WireConfig.thinking` lacks
  `xhigh`/`max` and `thinkingLevelMap`; add them only if pine's models map them. Optional: replay
  `reasoning_opaque`/`reasoning_details` if a host ever streams them (not vLLM/Spark).
- **`compaction.ts`: reusable unchanged.** Trigger, cut, split turn, summary request and its `max_completion_tokens`,
  the four prompts, the wrapper, the file lists: all identical at 1.8.0. Reserve and keep come from the harness file
  (Fausth 0.7.4 `when`); set them to pine's settings if pine changes the defaults.
- **`harness.yaml`:** the hooks (compaction, `after_answer`, validation texts and pi-schema reasons of gap 5) carry
  over; the system prompt and tools are pine's, not pi's. Note pi's `<cwd>` (and any AGENTS.md/skills) sections
  after pine's prompt unless pine forces the prompt.
- **`tools.ts`:** not reusable (pine has its own tools), except where pine wraps pi's tool factories (then mind the
  bash note changes above).
- **`run.ts`:** replay logic carries over; a proxy comparing headers should expect `X-Stainless-Package-Version:
  7.59.0` and pine's `User-Agent` version (see Headers).
- **Recording setup:** set `compat.supportsDeveloperRole` explicitly anyway (1.8.0's default for a custom host is
  `system`, as Mouseion's pi recordings had by setting it false), and `reasoning: true` if thinking should be sent.

## Could not determine (from pi's source alone)

- How pine sets its system prompt (override vs forced), its tools' declarations, its settings (compaction, retry,
  thinking level) and how it is packaged (which decides the `User-Agent` version): pine's own source or a recording.
- The exact `X-Stainless-OS`/`-Arch` normalisation strings for the recording machine (from `openai` 7.59.0
  `internal/detect-platform.js`, not traced value by value).
