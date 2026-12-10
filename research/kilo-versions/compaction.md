# Kilo CLI 7.8.32: compaction

From source (`session/compaction.ts`, `session/overflow.ts`, `kilocode/session/compaction*.ts`,
`kilocode/session/overflow.ts`, `session/prompt.ts`; paths under `packages/opencode/src/`) and one provoked capture
(`driver/scenarios/ks6-compact.json`: a configured 50,000-token window, a reply reporting 45,000 prompt tokens).

## With the wrapper's config: no compaction

The wrapper registers `kit.glm-5.3-flash` without a `limit` (as Harbor does for OpenCode). In OpenCode 1.x and Kilo a
config-only model the catalog doesn't know gets **`limit.context = 0`** (`provider/provider.ts:1626-1630`), and
`context === 0` switches overflow handling off:

- `isOverflow` (after each step): `if (model.limit.context === 0) return false`.
- Kilo's preflight compaction (`KiloSessionOverflow.shouldCompact`, before a request): needs
  `compaction.threshold_percent` in config **and** a non-zero context.
- A provider's "context too long" error is not retried and, with no window, not compacted: the turn fails.

So a Terminal-Bench run never compacts. OpenCode 2.2.7 instead assumes a 200,000-token window for an unknown model
and compacts at 170,000 estimated tokens; MiMo assumes 1,000,000. Whether to give Kilo KIT's real window is a choice
for the user (`harbor.md`).

## Pruning (applies even without a window)

Before each request Kilo measures `Buffer.byteLength(JSON.stringify(modelMessages))`; above **1,250,000 bytes**
(`REQUEST_PRUNE_BYTES`, `session/prompt.ts:131`, Kilo's change) it runs `compaction.prune({reason:
"payload-limit"})`: walking back from the newest message, it skips the last two user turns, keeps the newest 40,000
estimated tokens of tool output (`PRUNE_PROTECT`; `skill` results always kept), and marks every older completed tool
result as compacted when that frees more than 20,000 tokens (`PRUNE_MINIMUM`). Marked results are sent as
**`[Old tool result content cleared]`** from then on (persisted). Plain OpenCode 1.x prunes only with
`compaction.prune: true`. 1.25 MB of messages is roughly 300k tokens: reachable in a long run with big outputs, never
in the short ones.

## When a window is configured (provoked, `ks6-compact`)

Trigger: after a step, `tokens.input + output + cache` (`KiloSessionOverflow.count`) ≥ `usable` = `context −
maxOutputTokens` (or `limit.input − reserved`, reserved = min(20,000, output)); with 50,000/8,000 that is 42,000. The
next loop iteration runs a **separate summary request** and replaces the history:

**The summary request** (agent `compaction`, `agent/prompt/compaction.txt` plus Kilo's anchored template,
`kilocode/session/compaction.ts`):

```
{"model","max_tokens":8000,"reasoning_effort":"high","messages":[system, user],"stream","stream_options"}
```

- system: the soul + `You are a context summarization agent. …` (2,236 chars); no tools.
- user: `Here is the conversation so far:\n\n<conversation>\n[User]: <task>\n\n[Assistant reasoning]: …\n[Assistant tool
  call]: bash({"command":"wc -l notes.txt","description":"count"})\n[Tool result]: 2 notes.txt\n\n</conversation>\n\n
  Create a new anchored summary …` + a `<template>` (`## Objective`, `## Important Details`, `## Work State` with
  `### Completed/Active/Blocked`, `## Next Move`, `## Relevant Files`) and rules. The conversation is **rendered as
  text** (`kilocode/session/transcript.ts`), chunked when long (`compaction-chunks.ts`: several summary requests whose
  outputs are merged; not provoked).
- OpenCode 1.x sends the whole thread as messages plus `summary.txt`'s prompt; 2.2.7 the unchanged thread plus a user
  prompt (in-thread).

**The history afterwards** (next main request):

```
system (unchanged)
user      [ "What did we do so far?", <environment_details> ]
assistant "<the summary>"  (+ reasoning_content)
user      [ "Continue if you have next steps, or stop and ask for clarification if you are unsure how to proceed.",
            "\n\n<system-reminder>\nThe active agent has changed from compaction to code. …</system-reminder>\n",
            <environment_details> ]
```

Everything before is dropped from requests (`filterCompacted`, `trimBeforeLastSummary`); the task's own text survives
only inside the summary. (`What did we do so far?` and the continue prompt are OpenCode 1.x's; the agent-switch
reminder and the anchored template are Kilo's.) A failed summary is retried by `guardCompactionAttempt`; overflow
during the summary falls back to `compaction-payload-recovery.ts` (not provoked).

## For a rebuild

Nothing to build for the recording runs as configured. If the user sets a window, the compaction binding of
`harnesses/opencode/2.2.7/compaction.ts` is replaced: trigger on reported tokens, a separate request over a text
transcript, and `replace_context` with three new messages (synthetic user question, assistant summary, continue
prompt with the reminder), `keep: 0` (gaps.md row *Compaction shapes*). Pruning needs a way to rewrite earlier tool
results in place (new row proposed in `README.md`).
