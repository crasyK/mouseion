# dsh 0.2.2-rc.1: compaction

Source: `@deepseek-ai/dsh-compaction-basic` (policy, trigger, range selection, summary request, checkpoint),
`dsh-compaction` (engine, tool pairing), `dsh-compaction-tool-result-pruner`, `dsh-token-meter`. Read from the shipped
code; not triggered offline. Board: 13 % of trials on Flint, 12 % on Ripple, < 1 % elsewhere, 99 % of them right after a
rejected request (`../board-trajectories/threads/README.md`).

## 1. Trigger

Policy defaults (`compaction-basic`, nothing configured in the headless bundle): `thresholdRatio` 0.8, `headroomTokens`
65,536, `retainRatio` 0.16, summary `maxTokens` = headroom = 65,536, `compactionRetries` 1, `maxOverflowRetries` 1,
`auto` true.

```text
reserved   = request header's maxTokens (the configured route max) or 0 if none configured
budget     = window − reserved
threshold  = floor(min(window · 0.8, budget − 65,536))
retain     = floor(budget · 0.16)
```

Checked before a step against the token meter's measure of the session (route-reported usage where known, else
`ceil(chars/4)` + per-block overhead, tools included). With dsh's defaults (window 1,000,000, no configured max):
threshold 800,000, retain 160,000. With the board's GLM setup (1,048,576 / 131,072): threshold 838,860. A window of
200,000 without a configured max: threshold 134,464.

**Overflow path:** when the endpoint rejects a request as too long (pi-ai's overflow detection →
`CONTEXT_WINDOW_EXCEEDED`), dsh prunes, compacts with **retain 0** (everything but the system message), and re-sends
once (`maxOverflowRetries` 1). This is the board's common case: on 262k routes the request's `max_completion_tokens`
(the configured max) plus the input exceeded the window long before 80 %.

## 2. Stages

1. **Prune** (`toolResultPruner.pruneSession`): every tool result over 8,192 code points is replaced in place by its
   first 4,096 + `\n\n[... tool result middle pruned ...]\n\n` + last 1,024 code points. If the context is now below the
   threshold, stop (pressure path only).
2. **Select** the oldest span: from the first message after the system message up to the point where the newest
   messages worth `retain` tokens begin, moved back so no assistant tool call is separated from its results.
3. **Summarize** with one request (§3).
4. **Commit:** the span is replaced in the session surface by one user message (§4); the rest stays. Repeated up to
   `compactionRetries` + 1 times while still above the threshold.

## 3. The summary request

`ctx.llm.stream` on the session's routed provider and model (or a configured summarization pair), purpose `compaction`:

- `messages`: the **system message** (as the main request has it), the **span's messages only** (not the retained tail),
  then a user message with the instruction below.
- `tools`: the request header's tools (the same 23).
- `max_completion_tokens` 65,536 (`maxTokens`; still clamped by pi-ai), effort = the route's default.

Instruction (verbatim, lines joined with `"\n"`):

```text
You are now acting as a compaction engine for this AI coding assistant. Condense the conversation ABOVE into a structured checkpoint that lets another model resume the work with no loss of essential context.

Output EXACTLY the Markdown structure below: keep every section, in order. Use terse bullets, not prose paragraphs. Write "(none)" for an empty section — never drop a section.

## Primary Request and Intent
- [the user's original and evolving goals; quote verbatim where the exact wording matters]

## Key Technical Concepts
- [technologies, frameworks, patterns, and conventions in play]

## Files and Code
- [exact path: why it matters, key changes or snippets]

## Errors and Fixes
- [error: how it was resolved, plus any related user feedback]

## Pending Jobs
- [explicitly requested work not yet completed]

## Current Work
- [precisely what was in progress at this checkpoint]

## Next Step
- [the single next action, directly in line with the most recent request, or "(none)"]

## Critical Context
- [decisions and their rationale, constraints, user preferences, open questions, data needed to continue]

Rules:
- Write concise English engineering prose. Preserve exact file paths, commands, error strings, identifiers, numeric values, function signatures, and syntax fragments.
- Capture user feedback and explicit instructions faithfully, especially corrections.
- Do NOT mention this summarization request or that the context was compacted.
- Output only the checkpoint text: do not call any tool or take any other action.
- If the conversation already contains a <compacted-summary> block, it is a PRIOR checkpoint. Do not copy it forward verbatim: preserve still-true facts, drop stale ones, and merge newer information into a single consolidated summary under the same structure.
```

The summary's text blocks are kept (reasoning dropped). It fails if it has no text, stops at `length`, or is not
smaller (estimated) than the span it replaces.

## 4. The history afterwards

The span becomes one user message whose text blocks are `This is an automatically generated checkpoint condensing an
earlier span of the conversation to free up context. Treat the captured context as established background and build
on it without restating it. Continue the task directly from the messages that follow, without acknowledging this
checkpoint.\n\n<compacted-summary>`, the summary text, `</compacted-summary>`. On the wire these blocks are joined with
`""` (no newline before the summary's first character or before the closing tag unless the summary supplies one).

Request after compaction: `system`, the checkpoint user message, the retained messages (task and runtime context are
inside the span unless retained), then new steps. The system prompt and tools are unchanged; a new runtime-context
snapshot appears only if its text changed.

## 5. Manual

`/compact` (`command-compact`) exists but is not reachable in a headless single-task run.
