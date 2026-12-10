# Prospero 0.24.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). Collected per harness, not applied; the cross-harness view is
`docs/gaps.md`. Items P1–P4 here; `NOTES.md`'s gap table numbers the full list. Nothing here is decided.

**Every request fits 0.7.5 and the bytes match** (static check: 38 requests over four scenarios of the real binary;
recordings: see NOTES.md). Prospero's own argument repair and check, its unknown-tool text and its stop nudges map
onto `pre_check` `modify`/`reject`, `texts` with `{host}` and `stop` `continue` `wrap: false`. Two forms are missing
(P1, P2), two are fits worth a row (P3, P4).

## P1. A variable number of user messages before a request

- **Prospero:** after a step's tool results it may add, each as a user message of its own: the repeat guard's nudge,
  the todo reminder, then any number of notices (a background job ended, memory or instructions changed).
- **0.7.5:** one `add_context` per hook decision; several separate messages need several hooks.
- **Stand-in:** six `pre_request` hooks `pre1`…`pre6` on one handler with `with: {slot: "k"}`; slot 1 computes the
  list, each slot hands out one (a seventh message would be lost: the replay would fail on it).
- **Proposal:** `add_context` with a `messages` list (as `replace_context` has since 0.7.2), each item unwrapped and
  its own message. Small.

## P2. The call a `pre_check` hook is about

- **Prospero:** its guard, repair and check work on the model's call (its id, its raw text).
- **0.7.5:** a tool event's input carries `call.tool`, `call.args`, `call.raw` but not the call id; an unknown tool
  runs no hook at all. The host has to count calls itself (here: the guard hook moves a cursor; `host_text` for
  `unknown_tool` moves it for unknown tools).
- **Proposal:** `call.call_id` in the input of `pre_check`, `pre_tool` and `post_tool`. Small.

## P3. A repeat guard over a reply's set of calls (fits)

The same set of calls (name + repaired arguments, order-free) five replies in a row: none runs, each gets a fixed
text, then a nudge (cap 2), then the turn ends. `pre_check` `reject` per call and a `pre_request` `add_context`, then
`end`. Adds Prospero to Junie's loop-guard row.

## P4. Arguments sent back as the harness repaired them (fits)

Prospero sends the model's text back when it is a JSON object and its repair otherwise (`{}` when none):
`argument_text: as_sent` plus `pre_check` `modify` `shown: modified` with `args_text`. Covered by 0.7.0.

## Host-side (no proposal)

The model listing (`GET /models`) before the first request; call-id sanitising; the shell's excerpt, spill file and
elapsed text; a command over its timeout moved to a background job; the todo list's state (read from the session log,
as Prospero's validator normalised it); nudge counters and their caps (the handlers).
