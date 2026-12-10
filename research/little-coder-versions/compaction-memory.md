# little-coder 1.20.0: compaction, budgets, memory

No memory across runs in Terminal-Bench (`--no-session`; prompt-history and checkpoint are interactive or need the
edit tool).

## Compaction (none in the recordings)

- **context-watchdog** (little-coder): at each `turn_start` it reads `getContextUsage()` (the last usage plus
  estimates of later messages, as for the clamp) and once it reaches 80% of the window (26214 of 32768 tokens) calls
  pi's `compact()` mid-run, then sends a user message telling the model to continue without re-reading files. A
  compaction that frees under 5 points pauses the watchdog. Not reached: the largest prompt recorded was 13039.
  The copy doesn't port it; its replay notes `context-watchdog would compact here` if a recording gets there.
- **pi's own compaction** runs after `agent_end` (threshold: usage > window − reserve 16384, or an overflow error).
  The adapter ends the trial at the first `agent_end` and kills pi 3 s later, so such a summary request could only
  start inside those 3 s. Not reached.
- **Window size**: 32768 from `models.json` (the probes fail, `side-calls.md`); the clamp
  (`request-assembly.md`) shrinks `max_completion_tokens` once the estimate passes 28672 − 4096.

## thinking-budget

While a reply streams, `ceil(reasoning chars / 3.5)` over 4096 (the default profile's budget; GLM matches no model
profile) aborts the stream. The reply stays in pi's messages (and its estimate) but is never sent again; a follow-up
(`[thinking budget exceeded] Please commit to an implementation now. …`) is queued and delivered by
`agent.continue()` after `agent_end`, so in a Harbor trial it lands inside the adapter's 3 s window: one more request,
then the trial ends. Not reached in the recordings; the static check's `s2-thinking-budget` covers it.

## turn-cap and finalize-warn

The 41st `turn_start` aborts the run (40 requests). At the 36th, finalize-warn queues a follow-up asking for
`Answer: <value>` (a GAIA text, also in TB); it is delivered only where the loop would otherwise stop. Static check
`s3-turn-cap`.
