# little-coder 1.20.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Item numbers L1–L6 here; `NOTES.md`'s gap table numbers them 1–12. Nothing
here is decided.

**Every request fits 0.7.5 and the bytes match** (11 recordings, 83 requests; static check 67 requests over six
scenarios run through little-coder's own code). little-coder is pi with extensions; the extensions' hooks map onto
`user_prompt`, `pre_request`, `pre_check`, `post_response` and `stop` hooks with unwrapped texts. Two forms are
missing (L1, L2), the rest is the host's.

## L1. A guard's refusal as the bare tool result

- **little-coder:** write-guard is a `beforeToolCall` hook; it blocks a shell write to an existing file and the
  call's result is its text, bare (`Write refused — /etc/passwd already exists. …`). pi validates (and coerces) the
  arguments before any `beforeToolCall`.
- **0.7.5:** a `pre_tool` `deny` renders inside the hook wrapper (§9.3: "the tool message for that call is the
  wrapper alone"); only a `pre_check` `reject` gives a bare text, and `pre_check` runs before the schema check.
- **Stand-in:** `pre_check` `reject` (`lc_write_guard`) whose handler first repeats pi's check (`piReasons` after the
  coercion) and allows calls that would fail it.
- **Proposal:** `wrap: false` on `pre_tool` `deny` (as on `add_context` since 0.7.2): the result is `text`, whole,
  `ok: false`. Small; guards after validation are common (permission gates, path guards).

## L2. Calls of a cut-off reply answered without running

- **pi 0.83:** a reply that stopped at `length` keeps its calls in the conversation; none runs; each, known tool or
  not, gets `Tool call "<name>" was not executed: the response hit the output token limit, so its arguments may be
  truncated. Re-issue the tool call with complete arguments.`
- **0.7.5:** `pre_check` `reject` per call does it for declared tools; an unknown tool's call gets `unknown_tool`
  before any hook.
- **Proposal:** omp's OM5 (`docs/gaps.md`): `post_response` `modify` call items with `result`, the text that call
  gets without running. Adds a second harness to that row.

## L3. A reply aborted mid-stream (host-side)

thinking-budget aborts the stream once the reasoning passes its budget; pi keeps the partial reply in its messages
(it counts in the next clamp's estimate) but never sends it again, and a follow-up asks again. `post_response` `retry`
with an unwrapped text and `keep_reply: false` fits; what the estimate counts is the wire's. **Proposal: none.**

## L4. Requests after the run's end (host-side)

The adapter ends a trial at pi's first `agent_end` and kills pi 3 s later; follow-ups pi delivers after `agent_end`
(thinking-budget's) and pi's post-run compaction can send one more request in that window. A host's end of trial,
not the harness's. **Proposal: none.**

## L5. The output limit from a context estimate (host-side)

`max_completion_tokens = min(4096, max(1, window − estimate − 4096))`, as in the pi 1.5.2 rebuild's wire.
**Proposal: none** (the wire's).

## L6. Mid-run compaction at a share of the window (open, not ported)

context-watchdog checks usage at each `turn_start` and compacts at 80% of the window, then sends a "continue, don't
re-read files" message; a compaction that frees under 5 points pauses it. 0.7.4's `when` with a `tokens` bound (a
list since 0.7.5) and `replace_context` cover the trigger and the cut; pi 0.83's summary prompt would be ported as pi
1.5.2's was. Not ported here because no recording reached it (largest prompt 13039 of 26214). **Proposal: none
expected**; to be confirmed by a recording that compacts.
