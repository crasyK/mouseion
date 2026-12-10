# pi changelog entries between 1.2.0 and 1.6.0 that touch the model-facing layer

From `packages/{coding-agent,ai,agent}/CHANGELOG.md` at tag `v1.6.0` of github.com/earendil-works/pi. Selected by
hand from a keyword pass over the three changelogs (87 candidate entries); provider-specific entries for
Anthropic, OpenAI Codex/Responses, Bedrock, Gemini, Copilot, Kimi, OpenRouter, Groq and the TUI are left out unless
they change the generic Chat Completions path. Quotes are shortened with "…"; issue numbers kept.
"Effect" says what changes in the bytes a custom-provider run sends.

## 1.2.0 → 1.5.2

| Version | Package | Entry | Effect on requests |
|---|---|---|---|
| 1.3.0 | ai, coding-agent | "Changed model switching to drop thinking blocks from earlier assistant messages produced by a different model, instead of sending them as plain text" (#10995) | none within a single-model run |
| 1.3.0 | ai | "Fixed tool calls whose final arguments are malformed JSON silently running with only the fields parsed before the error; such calls now carry `argumentsError` and fail validation with the raw arguments text" (#10897) | new error text; replayed call arguments become `"{}"` |
| 1.3.0 | ai | "Fixed OpenAI-compatible responses showing thinking after the answer when a proxy such as LiteLLM sends reasoning and content in the same stream chunk" (#10926) | stored block order only; request bytes unchanged |
| 1.3.0, 1.4.0, 1.5.1, 1.6.0 | ai, coding-agent | several "Fixed automatic retry not triggering for …" (gateway upstream errors, "service is temporarily unavailable", "cut short after the reply had begun", "Connection closed.", socket codes) | which failures cause a retried (duplicate) request |
| 1.4.0 | ai | "Fixed whitespace-only tool output (for example a bare `\r\n` from bash) being sent as-is to OpenAI Completions … it now uses the same placeholder as empty output" (#8720) | `(no tool output)` instead of the whitespace |
| 1.4.0 | ai | "The default `User-Agent` is now `pi/<version> (<platform>; <runtime>; <arch>)` instead of `pi (<platform> <release>; <arch>)`" | header only |
| 1.4.0 | coding-agent | "Summaries now use the model's output limit, and `compaction.reserveTokens` only controls when compaction starts" (#9512, #9075) | summary request `max_completion_tokens` |
| 1.4.0 | coding-agent | "Fixed `/compact <instructions>` ignoring the instructions when summarizing the start of a turn that compaction splits" (#11058) | manual compaction only |
| 1.4.0 | coding-agent | "Fixed sessions breaking after recovery from a response cut off at the output limit: the truncated tool call was omitted but its tool results were kept" (#11227) | context after a `length` recovery |
| 1.5.0 | coding-agent | "Tightened system prompt" | preamble, tools tail, edit rules, docs section (`system-prompt.diff`) |
| 1.5.0 | ai, agent | "Tool arguments are validated as JSON Schema only; nothing runs through TypeBox's own validator any more …" (pi-schema) | validation error texts and coercion |
| 1.5.0 | ai | "Added `StreamingJsonParser` … and `ToolCallArgumentsStream`, which every provider now uses for streamed tool-call arguments" | parsing only (with #10897 above) |
| 1.5.1 | ai, coding-agent | "`openai-completions` no longer sends `\"tools\": []` when a request has no tools but the conversation contains tool calls or tool results; the field is omitted … set `compat.requiresToolsWithToolHistory: true`" (#11843) | only runs without tools |
| 1.5.1 | ai, coding-agent | "Fixed OpenRouter rejecting requests … The default output limit now leaves 15% of the estimated input unused, and near a full window at most 32,768 output tokens are requested" (#10497) | `max_completion_tokens` for models with maxTokens > 32768 (`request-assembly.md`) |
| 1.5.1 | ai | "Added `compat.requiresNonNullAssistantContent` …" (#8118) | opt-in; default unchanged (`null`) |
| 1.5.1 | coding-agent | "Fixed the bash tool reporting only `Command timed out` when the command had already exited but a background process … kept writing … The error now also reports the shell's exit code and when it exited" (#11613) | bash timeout text |
| 1.5.1 | coding-agent | "Fixed grep match lines, codemode output, compaction summaries of tool results … cutting an emoji or other non-BMP character in half when truncating" (#7121) | rare: truncation at a surrogate pair |
| 1.5.1 | coding-agent | "Fixed the read tool loading whole files into memory … it now streams the file and keeps only the shown lines" (#9654) | meant to be none |
| 1.5.1 | coding-agent | "Fixed the edit tool rewriting the line endings of untouched lines in files with mixed CRLF/LF or lone CR line endings …" (#8544) | file bytes on disk, not the result text |
| 1.5.1 | coding-agent | grep `glob` now relative to `path`; find/ls `limit` below 1 means 1; grep context from ripgrep (#7121 and others) | grep/find/ls only (not in the default tool set); grep `glob` description changed |
| 1.5.1 | coding-agent | "**Idle prompt cache warming**" (setting `cacheWarming` default `idle`) | none for a custom model without cache TTL/prices |

## 1.5.2 → 1.6.0

| Version | Package | Entry | Effect on requests |
|---|---|---|---|
| 1.6.0 | ai, coding-agent | "`openai-completions` now sends system messages of reasoning models … with the `developer` role only to `api.openai.com`; all other hosts … get `system`. Set `compat.supportsDeveloperRole` to override" (#10741) | system role for custom hosts with reasoning on; none when the leaderboard's `supportsDeveloperRole: false` is set |
| 1.6.0 | coding-agent | "Fixed `read` storing a note that the current model does not support images … The image is still replaced with a placeholder per request for models without image input" (#12131) | read result for images on text-only models |
| 1.6.0 | coding-agent | "The find tool's path patterns are now relative to the search directory …" (#12066), `./` patterns fixed (#12020) | find only (not default); its `pattern` description changed |
| 1.6.0 | agent | "Fixed tool calls skipped by an abort mid-batch getting no tool result …; each now gets an \"Operation aborted\" error result" (#9986) | only after aborts |
| 1.6.0 | ai | "Fixed tools with `strict: \"prefer\"` constrained sampling being sent in strict mode when their schema contains a node without a `type` …" (#12049) | none for a custom model (strict off) |
| 1.6.0 | ai | `parseChunkUsage` also reads a top-level `usage.reasoning_tokens` (seen in the source diff) | accounting only |
| 1.6.0 | coding-agent | bundled `openai` SDK 7.19.0 → 7.59.0 (package.json; not in the changelog) | `X-Stainless-*` headers |

## Entries checked and found not to matter here

Anthropic message threads (1.5.1), OpenAI GPT-6 `configuration_update` thinking changes (1.3.0), Codex/Responses
fixes, OpenRouter cost accounting, Kimi K3 settings, Gemini schema fixes, Bedrock strict limits, MCP and codemode
changes (codemode, `tool_search` and MCP tools are registered inactive and are not in the default tool set).
