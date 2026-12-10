# pi: context policy (compaction) in 1.2.0, 1.5.2, 1.6.0

Source: `packages/coding-agent/src/core/compaction/{compaction,utils}.ts`, `core/agent-session.ts` (`_checkCompaction`,
`_compactBeforeNextAssistantResponse`, `_runAutoCompaction`), `core/session-manager.ts` (`buildContextEntries`,
projection), `core/messages.ts` (summary wrapper), `core/settings-defaults.ts`. `compaction.ts` is identical in 1.5.2
and 1.6.0; the prompts and `messages.ts` are identical in all three.

## Policy

Append-only history, summarised when it nears the context window. Settings (same defaults in all three):
`compaction.enabled = true`, `reserveTokens = 16384`, `keepRecentTokens = 20000`.

**Trigger** (`shouldCompact`): `contextTokens > contextWindow − reserveTokens`.

- After each assistant reply: `contextTokens` = that reply's `usage.totalTokens` (input + output + cache read + cache
  write as reported by the server); for an error or zero-usage reply, the last valid usage plus a chars/3.5 estimate of
  later messages.
- Before each request (`_compactBeforeNextAssistantResponse`): the projected context estimated the same way.
- Overflow: a provider error recognised as context overflow (`isContextOverflow`, a list of error-text patterns; any
  HTTP 413 counts from ai 1.4.0 on), or a `length` stop below the model's own limit, compacts and retries the turn once.

With the leaderboard's settings the window is the model's own `contextWindow` from `models.json`; with none, 128000.

**Cut point** (`findCutPoint`): walk back from the newest message summing `ceil(chars/4)` per message (images 4800
chars) until at least `keepRecentTokens` (20000) is reached; cut at the nearest user or assistant message at or after
that point (never at a tool result). If the cut falls inside a turn, the turn's beginning is summarised separately
(split turn).

**What replaces the history** (`buildContextEntries`): `[current system message, summary as a user message, kept
messages from the cut on, later messages]`. The summary user message is:

```
The conversation history before this point was compacted into the following summary:

<summary>
{summary}
</summary>
```

`{summary}` is the model's text, then (if any) `\n\n<read-files>\n…\n</read-files>` and
`\n\n<modified-files>\n…\n</modified-files>` (sorted paths from read/edit/write tool calls). For a split turn:
`{history summary}\n\n---\n\n**Turn Context (split turn):**\n\n{turn prefix summary}`. A second compaction updates the
previous summary (the update prompt below) instead of summarising it again.

## The summary request

A separate Chat Completions request to the same model: no `tools` key,

- `messages`: `system` = the summarisation system prompt; one `user` message `[{"type":"text","text": <prompt>}]`;
- `reasoning_effort`: the session's thinking level (if the model reasons and the level is not off);
- `max_completion_tokens`:
  - **1.2.0:** history summary `min(floor(0.8 × reserveTokens) = 13107, model.maxTokens)`; turn prefix
    `min(floor(0.5 × reserveTokens) = 8192, model.maxTokens)`; then clamped to the context as usual;
  - **1.5.2 / 1.6.0:** `model.maxTokens`, clamped to the context (changelog 1.4.0, #9512: "Summaries now use the model's
    output limit").
- other keys as in a normal request (`stream`, `stream_options`, `store`).
- 1.5.2/1.6.0: a `/compact <instructions>` text is also appended to the turn-prefix prompt (`\n\nAdditional focus: …`);
  1.2.0 appended it only to the history prompt. Automatic compaction has no instructions.

The conversation is serialised to text, not sent as messages (`serializeConversation`):

- `[User]: <text>`
- `[Assistant]: <text blocks joined with \n>` (thinking omitted)
- `[Assistant tool calls]: name(key=<JSON value>, …); …`
- `[Tool result]: <text>`, cut to 2000 chars with `\n\n[... <n> more characters truncated]`
  (1.5.2/1.6.0 avoid splitting a surrogate pair at the cut)
- entries joined with `\n\n`.

History prompt: `<conversation>\n{serialised}\n</conversation>\n\n` + (`<previous-summary>\n{previous}\n</previous-summary>\n\n` on
update) + the instructions. Turn-prefix prompt: `# Conversation\n{serialised}\n\n# Instructions\n{turn prefix prompt}`.

### System prompt

```
You are a context summarization assistant. Your task is to read a conversation between a user and an AI assistant, then produce a structured summary following the exact format specified.

Do NOT continue the conversation. Do NOT respond to any questions in the conversation. ONLY output the structured summary.
```

### First summary

```
The messages above are a conversation to summarize. Create a structured context checkpoint summary that another LLM will use to continue the work.

Use this EXACT format:

## Goal
[What is the user trying to accomplish? Can be multiple items if the session covers different tasks.]

## Constraints & Preferences
- [Any constraints, preferences, or requirements mentioned by user]
- [Or "(none)" if none were mentioned]

## Progress
### Done
- [x] [Completed tasks/changes]

### In Progress
- [ ] [Current work]

### Blocked
- [Issues preventing progress, if any]

## Key Decisions
- **[Decision]**: [Brief rationale]

## Next Steps
1. [Ordered list of what should happen next]

## Critical Context
- [Any data, examples, or references needed to continue]
- [Or "(none)" if not applicable]

Keep each section concise. Preserve exact file paths, function names, and error messages.
```

### Update of an earlier summary

```
The messages above are NEW conversation messages to incorporate into the existing summary provided in <previous-summary> tags.

Update the existing structured summary with new information. RULES:
- PRESERVE all existing information from the previous summary
- ADD new progress, decisions, and context from the new messages
- UPDATE the Progress section: move items from "In Progress" to "Done" when completed
- UPDATE "Next Steps" based on what was accomplished
- PRESERVE exact file paths, function names, and error messages
- If something is no longer relevant, you may remove it

Use this EXACT format:

## Goal
[Preserve existing goals, add new ones if the task expanded]

## Constraints & Preferences
- [Preserve existing, add new ones discovered]

## Progress
### Done
- [x] [Include previously done items AND newly completed items]

### In Progress
- [ ] [Current work - update based on progress]

### Blocked
- [Current blockers - remove if resolved]

## Key Decisions
- **[Decision]**: [Brief rationale] (preserve all previous, add new)

## Next Steps
1. [Update based on current state]

## Critical Context
- [Preserve important context, add new if needed]

Keep each section concise. Preserve exact file paths, function names, and error messages.
```

### Split turn (beginning of the current turn)

```
The messages above are earlier context from an ongoing conversation. Later messages are stored separately and do not need to be reconstructed.

Create a concise checkpoint of the user's request and the progress shown above. This checkpoint will be placed before the later messages so the conversation can continue with the necessary context.

## Original Request
[What did the user ask for?]

## Progress So Far
- [Key decisions and work completed in these messages]

## Context Needed to Continue
- [Information from these messages needed to understand the later work]

Only summarize information explicitly present above. Do not infer or recreate later messages.
```

A summary reply that is an error, stops at `length`, or calls a tool fails the compaction ("…generation hit the token
cap and the summary is incomplete" for `length`).

## Differences between the versions

| | 1.2.0 | 1.5.2 | 1.6.0 |
|---|---|---|---|
| trigger, cut point, prompts, replacement | same | same | same |
| summary `max_completion_tokens` | 13107 / 8192 caps | model's maxTokens | = 1.5.2 |
| custom instructions on split turns | history prompt only | both prompts | = 1.5.2 |
| tool-result cut in serialisation | `slice` | surrogate-safe `sliceHead` | = 1.5.2 |
| recovery after a cut-off tool call | drops the call but kept its results (bug, #11227) | fixed in 1.4.0 | = 1.5.2 |
