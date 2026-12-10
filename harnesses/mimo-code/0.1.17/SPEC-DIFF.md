# MiMo Code 0.1.17: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for a round review, with the host
code that stands in meanwhile. Gap numbers are `NOTES.md`'s; cross-harness view in `docs/gaps.md` (Round 5).

Nothing here is decided. 0.7.2 already carries most of what MiMo needs: `post_response` renames and `end`,
`pre_check` with `shown: model|modified`, `replace_context` with `messages` (the loop reminder), context messages
(the title's second system message), `${NAME}` in hooks' `with` (reminders, the writer's task and nudges), line blocks
(the git line), `wrap: false` (the nudges).

## M1. A user message of several parts (gap 2)

- **MiMo:** the task and its synthetic reminders are text parts of one user message (`content: [{type: "text"}, …]`),
  three at first, four after the loop reminder.
- **Fausth 0.7.2:** a user message is one text; `wrap: false` contexts are messages of their own, not parts.
- **Stand-in:** the binding concatenates, the wire splits at the reminders' first lines.
- **Proposal:** `add_context` on `user_prompt` with `part: true`: the text is a further part of the user's message
  (rendered `parts` as context messages have them since 0.7.2, `text` joined with `"\n\n"`); a `replace_context` item
  `{role: user, parts: [...]}`.
- **Recurs:** Kilo CLI 7.8.32 (task + `<environment_details>`, the same split in its wire).

## M2. A declared tool that is never offered (gap 3)

- **MiMo:** `invalid` is registered (so a renamed call runs and is answered `The tool call is invalid: …`) but left
  out of every request's `tools` (`activeTools`).
- **Fausth 0.7.2:** every entry of `tools` is offered (§9); a call of an undeclared name is `unknown_tool`, and
  `pre_check` doesn't fire for it, so its arguments can't be replaced.
- **Stand-in:** `invalid` declared last; the wire drops it.
- **Proposal:** a tool member `offered: false` (runs when a hook renames a call to it; never in the request's
  `tools`); or let a `post_response` `modify` carry `args` for a renamed call (then no hidden tool is needed: the
  engine's `unknown_tool` text would need the original name as a placeholder).
- **Recurs:** OpenCode 2.2.7 O1 (an alias that is never offered); MiMo's `invalid` is OpenCode 1.x's.

## M3. A launched run that starts from the parent's context (gap 9)

- **MiMo:** the checkpoint writer's first request is the main request's system prompt and messages up to a boundary
  (assistant turns with tool calls and their results included), then its own task; the provider's prefix cache is the
  reason (a "fork-prefix parity invariant").
- **Fausth 0.7.2:** a launched run's only user message is its task (§13.1); its harness's `prompt` can take the
  parent's system prompt through a host value, but a run can't begin with assistant turns and tool results.
- **Stand-in:** `${PARENT_SYSTEM}` for the prompt (real Fausth); the wire puts the inherited messages in front of the
  writer's own.
- **Proposal:** §13.1 `context: inherit` with `upto: <index>` on a launch binding's answer contract: the launched
  run's conversation starts with the caller's `context[0:upto]` (from the hook input), rendered as the caller
  rendered it, then the task; its own `tools` and hooks as usual. The index is the host's (MiMo computes it from a
  token budget).
- **Recurs:** none built in Mouseion yet; MiMo's `actor` forks (gap 18) would need the same.

## M4. A `replace_context` that doesn't end the `pre_request` chain (gap 11)

- **MiMo:** in one step it can append the loop reminder to the task message and then fork a writer that sees it.
- **Fausth 0.7.2:** `replace_context` ends the chain (§5.2); the next hook doesn't run in that step.
- **Stand-in:** the checkpoint hook comes first (the rare step where both fire differs).
- **Proposal:** let `replace_context` chain like `modify` on `pre_request` (the next hook sees the replaced
  `context`); keep "ends the chain" for `retry`/`end`.
- **Fausth 0.7.5 (review 5):** adopted (§5.2): later `pre_request` hooks run on the replaced context. The copy's
  `loop-streak` now comes before `checkpoint`, as in MiMo.

## Not proposed

- **A forced tool answer** (the title's `StructuredOutput`, `tool_choice: "auto"`): a one-tool harness covers it.
- **The frozen system prompt** (`SessionPrefixSnapshot`): a Fausth prompt is fixed per run anyway.
- **Token thresholds** for side runs: `usage` in the `pre_request` input suffices.
- **The validator's verdict** (gap 12): it reads files the writer wrote; that's the tools' world, not the spec's.
