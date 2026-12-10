# Gemini CLI 0.71.1: compaction

Source: tag `v0.71.1`, `packages/core/src/context/chatCompressionService.ts`, `core/client.ts` (`tryCompressChat`,
`startChat`), `prompts/snippets.ts` (`getCompressionPrompt`); the two requests and the history afterwards were captured
offline with a forced compression (README §Method, `example-request-0.71.1.json`).

Gemini CLI has three mechanisms that shrink the context; only the first is a "compaction" with a model call. The other
two (masking, collapsing) rewrite old tool results without a model call (`tool-results.md` §4).

## 1. Trigger

Before every turn (`processTurn` → `tryCompressChat(prompt_id, false)`), when `experimental.contextManagement` is off
(default):

- `originalTokenCount` = the last reported `promptTokenCount` (else an estimate);
- compress if `originalTokenCount ≥ model.compressionThreshold (0.5) × tokenLimit(model)`; `tokenLimit` is 1,048,576
  for every unknown model, so the trigger is **524,288 tokens**: KIT/GLM rejects far earlier, so in a Harbor run the
  automatic compression **never fires** (the CLI would see a context-overflow API error instead);
- a previously failed compression (`COMPRESSION_FAILED_INFLATED_TOKEN_COUNT`) switches to truncation only.

**Split point** (`findCompressSplitPoint`, keep the newest 30% by characters): the history is cut only before a
**plain user turn** (not a function response). In a headless run the only plain user turns are the session context,
the task, and loop-recovery or nudge texts, so a compression usually finds nothing to compress (forcing it on a
history of task + tool turns returned NOOP offline). It needs e.g. a `System: Potential loop detected …` turn late in
the history (as in the captured forced run).

## 2. The two requests

1. **Summary:** `POST …/models/gemini-3.1-pro-preview-customtools:generateContent` (alias `chat-compression-default` →
   `gemini-3-pro-preview` → resolved to the 3.1 custom-tools model), `systemInstruction` = `compression-prompt-0.71.1.txt`
   (3,388 chars: `You are a specialized system component responsible for distilling chat history into a structured XML
   <state_snapshot>.` …), no tools, `generationConfig` temperature 1, topP 0.95, topK 64, thinking level HIGH;
   contents = the history to compress (original, or truncated to the 50,000-token function-response budget when it
   would not fit) + user `Generate a new <state_snapshot> based on the provided history.\n\nFirst, reason in your
   scratchpad. Then, generate the updated <state_snapshot>.` (with a previous snapshot: `A previous <state_snapshot>
   exists in the history. You MUST integrate …`). Consecutive same-role contents are **not** merged here, and no
   synthetic signatures are added.
2. **Probe (verification):** the same + the summary as a model turn + user `Critically evaluate the <state_snapshot> you
   just generated. Did you omit any specific technical details, file paths, tool results, or user constraints mentioned
   in the history? If anything is missing or could be more precise, generate a FINAL, improved <state_snapshot>.
   Otherwise, repeat the exact same <state_snapshot> again.`

The final summary is the probe's text (trimmed), else the first summary. Through KIT both requests fail (unknown model)
→ empty summary → `COMPRESSION_FAILED_EMPTY_SUMMARY`, history unchanged.

## 3. The history afterwards

`startChat(newHistory)`: a new chat with a freshly built system instruction (now with `[Active Topic: …]` if a topic is
set) and

```text
user  : [<session_context> (rebuilt: new date/tree), <final summary>]    (two parts after merging)
model : "Got it. Thanks for the additional context!"
…     : the kept tail (from the split point, function responses truncated to the 50,000-token budget)
```

The original task text is gone if it was before the split point (captured: the task was summarised away). The new
token count is computed (`countTokens` only with media); if it is larger than before, the compression is discarded.

## 4. Fausth view

A summary request plus a probe request (two side requests), then a history `[env + summary, fixed ack, tail]` with a
re-rendered system prompt and environment part: gap 7 / D4 territory with two additions (a second "verify" request;
the environment context re-rendered into the summary turn).
