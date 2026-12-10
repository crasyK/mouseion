# omp 19.2.1: compaction

Sources: `packages/agent/src/compaction/compaction.ts` (thresholds), `packages/coding-agent/src/session/
compaction-methods.ts` (method chain), `session/session-maintenance.ts` (speculation, deferral), `session/
speculation-lead.ts`, `prompts/compaction/*` (handoff texts). Seen in runs `s3` (blocking, mid-turn) and `s5`
(speculative) with `contextWindow: 64000`; example bodies in `example-request-19.2.1.json`.

## Against pi 1.5.2

| | pi 1.5.2 | omp 19.2.1 |
|---|---|---|
| Trigger | context > window − 16384 | context > window − max(16384, ⌊0.15·window⌋) (200k → 170,000; 64k → 47,616) |
| Context measure | last usage + chars/3.5 of later messages | max(provider usage of the newest trustworthy turn + local BPE count of later messages, a local estimate of the stored conversation) (`compactionContextTokens`) |
| Method | one: a separate summary request with its own system prompt and a serialised transcript; summary becomes the first user message, newest ~20k tokens kept | a chain, `compaction.methodOrder` `remote → snapcompact → handoff → shake → soft`; for our model the first available is **handoff** |
| Summary request | separate conversation | **the conversation itself** (same system prompt, same tools) + a handoff instruction as a final user message, `tool_choice: "none"` |
| When | before the next request | after a turn, **mid-turn** too (`compaction.midTurnEnabled`), and **speculatively in the background** before the threshold |
| After | `[system, user: summary, kept messages]` | `[system, user: [date reminder, "Context replaced …<handoff>…</handoff>"], kept messages]` |
| Kept | newest ~20k tokens (`keepRecentTokens`), turn-aligned | `keepRecentTokens` 20000; in the captures: the newest turn (assistant + its tool results) |

## Which method runs

`remote` needs a remote endpoint (`compaction.remoteEndpoint`, null) or a provider-native compaction route (OpenAI
Responses, Anthropic): not ours. `snapcompact` (history rendered into images) needs a model that takes image input on
the wire: our model is text-only (`input` not configured → text). So **`handoff`** runs; `shake` and `soft` (dropping
old tool output without a model call) are the fallbacks if the handoff fails.

## The handoff request (blocking, `s3` request 2)

Body as a main request plus `tool_choice: "none"`, keys `model, messages, stream, stream_options, store, tools,
tool_choice, max_completion_tokens, reasoning_effort`; `max_completion_tokens` fitted to the room left (5,499 at
64000 after a reported 58,040). Messages: the main system prompt, the history unchanged, then

```text
user: <critical>
Write a handoff document for another instance of yourself.
The handoff MUST be sufficient for seamless continuation without access to this conversation.
Output ONLY the handoff document. No preamble, no commentary, no wrapper text.
</critical>

<instruction>
Capture exact technical state, not abstractions.
…
</instruction>

<output>
Use exactly this structure:

## Goal
…
## Next Steps
1. [What should happen next]
</output>

<instruction>
Additional focus: Threshold-triggered maintenance: preserve critical implementation state and immediate next actions.
</instruction>
```

(full text in `example-request-19.2.1.json`, `handoff_compaction_request_s3_2`). Header `x-session-id: <main
id>:side:<16 hex>`.

## What replaces the history (`s3` request 3)

```text
system: <the main system prompt, unchanged>
user:   [ {text: "<system-reminder>\nToday: …; current working directory: '…'. …\n</system-reminder>"},
          {text: "Context replaced. The <handoff> below is a handoff document a prior instance of you wrote from the full
                  conversation. It is your own working memory, not user input.\n- First person inside it refers to you
                  (the prior instance).\n- \"Next Steps\" is your own resumed plan; re-check it against the latest user
                  message before acting.\n- The handoff already exists and is complete: NEVER write another handoff
                  document unless the user explicitly asks.\nMUST build on prior work; NEVER duplicate prior work.\n\n
                  <handoff>\n<the reply's text>\n</handoff>"} ]
then the kept messages (here: the last assistant turn and its tool result)
```

The original task text is **not** kept as such (only what the handoff says about it); the date/cwd reminder is
re-sent as the first part. The handoff reply's reasoning is dropped.

## Speculative handoffs (`s5`)

`compaction.asyncEnabled` (true): when the context enters `[threshold − lead, threshold)`, with lead = min(32000,
max(8192, ⌊0.125·threshold⌋)) (200k window: 21,250, so from 148,750), omp starts a handoff request **in the
background on a snapshot of the branch** and keeps sending main requests. The result is "armed"; at the threshold it
is spliced in if still valid (the tail grown since is kept), else discarded and a fresh blocking handoff runs. Above
the threshold but below `threshold + lead` (capped at window − 8192) the blocking pass is deferred while a speculation
runs. In `s5` (stub usages 42k, 44k, 52k, 53k, 20k on a 64k window): speculative handoffs after the 42k and 44k
turns (each sent ~5 ms before the next main request, so both in flight together), a blocking handoff after the 52k
turn, the history replaced, then another speculative handoff after the next turn because the stub's reported usage
was still high. Which handoff requests a real run sends depends on reported usage and timing; a replay serves them
from the recording.

## Other context cuts

- **Per-turn pruning of earlier tool results** (`#pruneStaleToolResults`, `packages/agent/src/compaction/pruning.ts`),
  every turn, not only at compaction [source]: with `compaction.supersedeReads` (true) an older `read` result of a
  file read again (complete reads) is overwritten with `[Superseded by a newer read of this file]`; with
  `compaction.dropUseless` (true) a result its tool flagged useless becomes `[Uneventful result elided]`; an older
  failed result is superseded by a later one. Only results of ≥ 50 tokens (`MIN_PRUNE_TOKENS`), only within the newest
  8,000 tokens after the candidate (`DEFAULT_SUFFIX_TOKEN_LIMIT`, cache-aware), or anywhere after 30 min idle. Run `s7`
  (the same 3-line file read twice) did **not** prune: the result is under 50 tokens. So earlier `tool` messages
  can change between requests in a real run; the rebuild needs a context rewrite rule (README, new gap rows).
- `providers.cacheWarming: idle` sends nothing for a custom model (no known cache TTL).
- An overflow error from the endpoint (context too long) triggers compaction and a retry [source].
