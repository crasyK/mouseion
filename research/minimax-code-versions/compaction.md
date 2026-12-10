# MiniMax Code 0.7.10: compaction

Source: the context manager (`agent-modules/context-manager/src/{settings,provider-budget}.ts` in the public snapshot;
the same constants in the 0.7.10 bundle: `reserveTokens:16384, keepRecentTokens:2e4, minMessagesToCompact:4,
contextWindowFallback:128e3, safetyMarginTokens:2048`), `local-runtime-v2/src/service/turn-system/compaction/`.
Captured in run `m4cmp` (`compaction-request-last-message-0.7.10.txt`, `compaction-after-0.7.10.txt`, examples 4–5).

## Trigger

A custom model's limits default to window 200,000 and output 16,384 (`{contextWindow: 2e5, maxTokens: 16384}`).

```text
outputReserve  = min(output 16,384, floor(window / 4))                 → 16,384
trigger        = floor((window − outputReserve) × 95 / 100)            → 174,435
providerLimit  = min(floor(window × 0.95), window − 16,384, window − outputFloor − 2,048)
automatic      = min(providerLimit, trigger)  (a configured contextManagement.compactionTriggerAt can only lower it)
```

The count comes from the provider's reported usage (`m4cmp`: 10,000 after round 1, 195,000 after round 2 → compaction
before request 3). MiniMax-M3 at 512K/1M windows uses 90% instead. Windows as shipped (decision 11): 174,435 with KIT's
model unless the wrapper sets `limit.context`.

## The checkpoint request ("shared prefix")

The main request unchanged (developer prompt, catalog, context + task, the whole history, **tools kept**, same
`reasoning_effort`, `max_completion_tokens` 16,384 = min(model output, max(reserve 16,384, window/8))) plus a last user
message (content parts) with: `CRITICAL: Respond with TEXT ONLY. Do NOT call any tools. The tools in this request are
listed only so it matches the preceding conversation; …`, `<checkpoint-protocol>` (how to write a loss-aware
checkpoint: untrusted history, eight sections `## Goal`, `## Constraints & Preferences`, `## Completed Work`, `## Current State`, `## Blockers`, `## Key Decisions`, `## Pending User Asks`, `## Critical Context & Relevant Files`), `Checkpoint control:
summarize the preceding conversation now. …`, and a `REMINDER: Do NOT call any tools.` line. An isolated variant
(protocol as system prompt, no tools) exists in source; this run used the shared prefix.

## The history after (request 5)

```text
developer  unchanged
user       The conversation history before this point was compacted into the following summary:\n\n<summary>\n<reply text>
           \n\nFiles from before this compaction:\n- Full conversation history … snapshots: ${DATA_DIR}/v2/sessions/<date>/<session dir>/snapshots
           \n- Tool images and oversized tool outputs: …/reports/tool-outputs\nRead them when you need exact details …
           \n\nHost note: `Recent user queries` below are …\n\n<mavis-context-appendix version="6">\n## Recent user queries
           \n### Query\n- Text: "<task>"\n- Timestamp ms: <ms>\n</mavis-context-appendix>\n</summary>
user       <system-reminder> <deferred-tool-catalog> … (re-sent)
user       <system-reminder>\nsessionId: ${SESSION_ID}\n</system-reminder>
```

No message of the old history is kept (`keepRecentTokens` 20,000 did not keep the short tail here; with larger rounds
it may), the agent-context reminder is replaced by a bare session-id reminder, and the task survives only inside the
appendix. The summary text is the model's reply as is.

## Other stages (source, not exercised)

Tool-result archiving and trimming (`tool-result-archiver.ts`, `tool-trim-admission.ts`: oversized results moved to
`reports/tool-outputs`), history reduction, and todo/background cadence reminders belong to the same compactor.
