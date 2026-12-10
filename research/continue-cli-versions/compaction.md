# Continue CLI 1.5.47: compaction

Source: `extensions/cli/src/compaction.ts`, `stream/streamChatResponse.compactionHelpers.ts`, `.autoCompaction.ts`,
`util/tokenizer.ts`. Provoked offline in `cncompact` (`defaultCompletionOptions.contextLength: 20000`, reads of a
9,000-character file): `compaction-request-1.5.47.json` (the summary request, abridged) and
`compacted-request-1.5.47.json` (a later main request).

## Numbers

- Window: `defaultCompletionOptions.contextLength`, default **200,000** (no model lookup for a custom name).
- Output reserve: `maxTokens`, default `ceil(min(0.35 × window, 64,000))` = 64,000 (never sent).
- Threshold: `window − maxTokens − min(max(maxTokens, ceil(0.2 × (window − maxTokens))), 15,000)` =
  200,000 − 64,000 − 15,000 = **121,000 tokens**, counted with `gpt-tokenizer` over system message, tools and history.
- Checked before each request (`handlePreApiCompaction`), after tool results (forced if over the limit), and at
  the end of each iteration (`handleNormalAutoCompaction`).
- Separately, before every request, `validateContextLength` drops the **newest** messages (`pruneLastMessage`: the
  last call/result pair or user turn) until the estimate fits in `window − ceil(0.35 × window)`.

## The summary request

An ordinary streamed turn through the same loop (`streamChatResponse(…, isCompacting=true)`): same system message, same
11 tools, the whole history, plus one user message:

```text
Please provide a concise summary of our conversation so far, capturing the key context, decisions made, and current state. Format this as a single comprehensive message that preserves all important information needed to continue our work. You do not need to recap the system message, as this will remain. Make sure it is clear what the current stream of work was at the very end prior to compaction so that you can continue exactly where you left off without missing any information.
```

(If that request itself would not fit, the newest messages are pruned first.) The reply's text is the summary.

## The compacted context

The history becomes `[assistant(summary)]` (the item marked `conversationSummary`), so the next request is

```json
[{"role":"system","content":"…"},{"role":"assistant","content":"<summary>"}]
```

— **the task's user message is gone**; only the summary carries it. Further turns append to it. If the model's
answer after a compaction would end the run, the CLI adds `{"role":"user","content":"continue"}` and asks again
(`handleAutoContinuation`, once per compaction). Seen in `cncompact`: main, main, summary, main
`[system, assistant]`, main, summary, main `[system, assistant]`, main `[system, assistant(summary),
assistant("Finished after compaction."), user("continue")]`.

With KIT's GLM window and the 200,000 default, compaction needs ~121k tokens of context: rare in Terminal-Bench.
