# DR Tulu 2 9ef5fd0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a trained search agent's budgeted tool loop?

**Yes, with three host handlers, and the bytes match** (static check ALL OK; the smoke and the questions replay
token-identical, `runs/2026-12-10-dr-tulu2-rec1/README.md`). The loop itself (prompt, two tools, calls in order,
the provider's argument text sent back) is plain Fausth. What stays host code is DR Tulu's *tool-call budget*: a
count that excess calls answer with a text instead of ending the run, notices appended to tool messages at
thresholds, and a stop rule checked on each reply.

## T1. `post_tool` `replace` without the wrapper (gap 1)

- **DR Tulu:** the budget notices are appended to the tool message itself (`<result>\n\n<notice>`), no framing.
- **Fausth 0.7.5:** a `post_tool` `replace` is always rendered in the hook wrapper (§9.3: "the tool message is the
  wrapper alone"); `wrap: false` exists only on `add_context`, `continue`, `retry` and `replace_context`.
- **Stand-in:** `wire.unwrap` takes the `drtulu_budget` wrapper off the tool message.
- **Proposal:** `wrap: false` on `post_tool` `replace`: the tool message is `text` as it is.
- **Recurs:** any harness that annotates tool results in place (budget counters, truncation notes); see the
  "A hook's user text without the wrapper" rows in `docs/gaps.md`.

## T2. A tool-call budget that answers excess calls instead of ending the run (gap 2)

- **DR Tulu:** after 20 counted calls, further calls in the same reply aren't executed; each gets
  `Tool not executed: tool-call budget exhausted. <final warning>`; calls whose arguments don't parse don't count.
- **Fausth 0.7.5:** `limits.max_tool_calls` counts every call and ends the run (`limit`).
- **Stand-in:** `limits` set out of reach; a `pre_check` handler (`drtulu_check`) keeps the count and `reject`s.
- **Proposal:** a budget form with an over-budget text and a rule of what counts (parsed calls only), e.g.
  `limits.tool_budget: {calls: 20, over: <text>, count: parsed}`.

## T3. Threshold notices from usage and turns (gap 3)

- **DR Tulu:** one notice when the output tokens left (from the provider's `usage.completion_tokens`) fall to 10 %
  of 262,144, one when the turns left fall to 10 % of max_turns, and a final-call notice on the budget's last call.
- **Fausth 0.7.5:** `when` conditions count log entries (§5.5) but not usage tokens, and fire hooks, not appended
  texts.
- **Stand-in:** the `post_tool` handler (`drtulu_budget`) holds the counters and answers `replace`.
- **Proposal:** a `when` condition on summed `usage` members (`usage: {completion_tokens: {at_least: n}}`), which
  together with T1 would let the notices be `post_tool` hooks in the file.

## T4. Unknown tools skip `pre_check` and `post_tool` (gap 5)

- **DR Tulu:** an unknown tool goes through the same budget check and count as any call and gets `'<name>'`
  (Python's `KeyError` text), with the notices appended.
- **Fausth 0.7.5:** an unknown tool gets the `unknown_tool` text directly; no `pre_check`, no `post_tool` (§8).
- **Stand-in:** the whole logic in `host_text("unknown_tool")` (`{host}`).
- **Proposal:** run `pre_check` and `post_tool` for unknown tools too (with `tool: null`), or a flag that does.

## T5. Rollout retries (gap 6)

- **DR Tulu:** `generate.py` runs a failed rollout (a model error after the SDK's resends, an unreadable answer)
  again from the start, up to three attempts, all against the same question.
- **Fausth 0.7.5:** nothing above one run; the runner starts a new run per attempt over the same recording.
- **Proposal:** none needed (an evaluation driver's concern, like Harbor's trials); noted for the cross-harness view.

## T6. Reply fields the engine doesn't keep (gap 7)

- **DR Tulu:** assistant messages go back with `content: null` when the reply had none and `reasoning_content`
  exactly as read (null, "" or text).
- **Fausth 0.7.5:** the log keeps `text` ("" for none) and `reasoning`; the null/"" difference is lost.
- **Stand-in:** the wire keeps those two fields per reply (`wire.extras`).
- **Proposal:** none (wire detail; recurs across Chat Completions entries).
