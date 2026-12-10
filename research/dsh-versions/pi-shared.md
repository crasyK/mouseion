# dsh 0.2.2-rc.1 and pi 1.5.2: what the request path shares and what it changes

For starting dsh's rebuild from pi's (`harnesses/pi/1.5.2/`, `../pi-versions/`). dsh imports pi's LLM layer,
`@earendil-works/pi-ai`, as a library; pi 1.5.2 bundles the same library at 1.5.2 inside its CLI. Everything below the
pi-ai call is therefore the same code; everything above it is dsh's.

## 1. Versions

| | pi 1.5.2 | dsh 0.2.2-rc.1 |
|---|---|---|
| pi-ai | 1.5.2, bundled into `dist/bundle/cli.js` (fixed) | `^1.3.0` from npm at install time: 1.5.0 on the board (2026-11-09), 1.6.1 on 2026-11-26; the repo's own pnpm lock is 1.3.0 + a patch that npm installs do not get |
| OpenAI SDK under pi-ai | 7.19.0 (bundled) | pi-ai's range: 7.19.0 with 1.5.x, 7.59.0 with 1.6.1 |
| Modules used | `api/openai-completions`, `api/simple-options`, `utils/estimate`, `api/transform-messages` | the same, imported as `@earendil-works/pi-ai/api/openai-completions.lazy` through a static provider (`createProvider`), plus `providers/all` (catalog) and `utils/overflow` |

`openai-completions.js` 1.5.2 → 1.6.1 differs only in the developer-role default, OpenRouter finish reasons and one
usage field; 1.5.0 → 1.5.2 in `prompt_cache_key` gating, `requiresToolsWithToolHistory` and
`requiresNonNullAssistantContent` (both false here), and the max-token clamp (§3). **For this route the bodies are
byte-identical across 1.5.0, 1.5.2 and 1.6.1** (checked offline on the board's request 1, title call and request 6, and
on the Mouseion setup).

## 2. Shared exactly (pi-ai code, same compat for a custom host)

| Part | Rule (both) |
|---|---|
| Body key order | `model, messages, stream, stream_options, store, max_completion_tokens, tools, reasoning_effort` (`buildParams`; `prompt_cache_key`/`temperature`/`tool_choice` absent) |
| `store: false`, `stream_options.include_usage` | yes |
| `reasoning_effort` | `thinkingLevelMap[level] ?? level`, omitted at `off` |
| Tools | `{"type":"function","function":{name,description,parameters}}`, no `strict` |
| Assistant `content` | non-blank text blocks joined with `""`, else `null` |
| Earlier reasoning | sent back under the streamed field (`reasoning_content` on KIT), thinking blocks joined with `"\n"`; or `reasoning_details` when the stream carried them |
| Tool-call arguments | `JSON.stringify` of the parsed object (`model_order`); malformed → `"{}"` |
| Tool result | `{"role":"tool","content","tool_call_id"}`, text blocks joined with `"\n"`; whitespace-only text → `(no tool output)` |
| Empty assistant turns | skipped |
| Call ids | unchanged |
| Stream parsing | pi-ai's (`reasoning_content`/`reasoning`/`reasoning_text`/`reasoning_details`, tool-call deltas by index, usage chunk) |
| `max_completion_tokens` formula | `clampMaxTokensToContext` (pi-ai ≥1.5.1 margin rule), chars/3.5 estimate |
| System role | `system` when `compat.supportsDeveloperRole: false` (both the board's dsh patch and our pi recordings set it) |

So pi's `wire.ts` body builder, stream parser and clamp carry over.

## 3. What dsh changes (above pi-ai)

| Part | pi 1.5.2 | dsh 0.2.2-rc.1 | Effect on the rebuild |
|---|---|---|---|
| System prompt | pi's prompt (tool list, guidelines, docs, `${CWD}`) | dsh's sections (`prompt-assembly.md`), `{{model}}` | new data |
| Tools | read, bash, edit, write | 23 dsh tools, alphabetical | new data + tool pack |
| User message content | array of text parts `[{"type":"text","text":…}]` | **plain string** (dsh flattens text blocks with `""`) | wire: string form |
| First user messages | the task | task, [AGENTS.md reminder], runtime-context snapshot (separate messages) | host contributions not merged |
| `maxTokens` passed to pi-ai | none (model `maxTokens`, pi's default 16,384 or `models.json`) | the configured `maxTokens`, else none → dsh's default model `maxTokens` **128,000** | value |
| Window | `models.json` (pi default 128,000; our runs 200,000) | configured, else dsh default **1,000,000** | value |
| Estimate input | real usage of the last reply + chars/3.5 of later messages | **zero usage on every replayed reply** → chars/3.5 of the whole context | clamp input differs (inert below ~85 % of the window) |
| `sessionId` | pi's session id (only feeds `prompt_cache_key`, not sent here) | dsh's session id (same) | none |
| Headers | `User-Agent: pi/1.5.2 (linux; node/…; x64)` | `User-Agent: deepseek-harness/0.2.2-rc.1 (+https://github.com/deepseek-ai/deepseek-harness)` | header only |
| Retries | pi-ai provider retries + agent retries (3) with a byte-identical re-send | pi-ai retries off; dsh retries 5× on 429/5xx/timeout/transport/empty | same request re-sent |
| Tool-result text | pi's tools | dsh's renderers (`tool-results.md`); empty → `(no output)` before pi-ai sees it | tool pack |
| Argument validation | pi-schema messages | dsh's validator: `invalid arguments: <violations>` | new catalogue |
| Compaction | pi's (trigger window − 16,384, separate summary request, summary as first user message + newest n) | dsh's (`compaction.md`) | new shape |
| Side calls | none in print mode | title call at the start | binding |
| `length` stop | pi compacts or ends | dsh ends the turn | |

## 4. What this means for phase 2

Copy `harnesses/pi/1.5.2/wire.ts` and change: user content as strings; `maxTokens` from the configured value or
128,000 and the clamp's input from characters only; the `User-Agent`. Keep the stream parser and the reasoning rules.
The prompt, the 23 tools, the first-turn messages, compaction and the title binding are new.
