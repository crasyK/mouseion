# Cline CLI 3.0.75: compaction

Source: tag `cli-v3.0.75`, `sdk/packages/core/src/extensions/context/{compaction,agentic-compaction,compaction-shared,
summary-generation,basic-compaction}.ts`, `apps/cli/src/utils/compaction-mode.ts`. From source; no compaction request
was produced offline.

## 1. Mode and trigger

- CLI default `--compaction agentic` (`buildCliCompactionConfig(undefined)` → `{enabled: true}`, strategy `agentic`);
  `basic` (no model call) and `off` are the alternatives. Harbor passes none.
- Runs as a prepare-turn step before each model request. **Auto** mode needs a known input limit: for an
  `openai-compatible` model the fallback model info gives `contextWindow` and `maxInputTokens` 128,000, so it is known.
- `requestInputTokens` = an estimate of system prompt + messages + tools (4 chars per token, images counted extra),
  scaled up when the provider's reported input tokens for the previous request exceed the estimate (factor ≤ 4).
- **Compact when the estimate ≥ 90% of the (scaled) limit** (`COMPACTION_TRIGGER_RATIO`), i.e. ~115k estimated tokens
  for 128,000; also forced after a provider context-overflow error (`overflow_recovery`).

## 2. The summary request (agentic)

- Cut: keep the newest messages worth ≥ 20,000 estimated tokens (`DEFAULT_PRESERVE_RECENT_TOKENS`) at a safe boundary;
  summarise the rest (only what came after a previous summary).
- One request through the same provider (`generateSummary` → `createHandlerAsync(...).createMessage`): system
  `Summarize the provided coding session into a concise continuation note with detailed next steps.`; one user message:

```text
Summarize this session for continuation. Be concise and factual.

## Goal
One sentence: what is being built or fixed.

## State
- Done: completed steps
- In Progress: current work
- Blocked: blockers or open questions

## Highlights
Key technical choices or notable findings (omit if none).

## Next
Immediate next steps.

## Files
Read: <files read or none>
Edited: <files edited or none>

[Previous summary:
<summary>]

Conversation:
<serialised transcript>
```

  The transcript (`serializeMessage`): `[User]: <text>`, `[Bot]: <text>`, `[Bot thinking]: <≤2,000 chars>`,
  `[Bot tool calls]: <name>(<key>=<JSON value>, …)`, `[Tool result]: <flattened, ≤2,000 chars>`, file and image lines;
  messages joined with blank lines. `max_tokens` 8,192 (or the model's lower limit), thinking switched off where the
  model allows (`preferThinkingOff`), no tools.
- An empty summary skips the compaction (history unchanged).

## 3. The history afterwards

`[{role: "user", content: "Context summary:\n\n<summary with a ## Files section ensured>"}, …kept messages]`; the
system prompt and the completion reminder logic are unchanged. The summary message carries metadata
(`kind: compaction_summary`) that is not sent.

## 4. Fausth view

A summary request with its own system prompt and a serialised (not message-shaped) transcript, then a history that
starts with a user summary message followed by the kept tail: like OpenCode's and pi's "one user message + newest n"
(gap 7, now in the file since 0.6: `keep` by tokens, `wrap`), plus a transcript serialiser that the binding must
reproduce.
