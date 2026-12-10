# AIDE ML 0.2.2: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question of the pilot: can Fausth express a request built from a chosen node?

**Yes, with what 0.7.5 has, and the bytes match** (static check ALL OK). The form: a `pre_request` hook answers
`replace_context` with `messages: []` and `system:` one of four texts held in the hook's `with`, filled with host
values (`${MEMORY}`, `${PARENT_CODE}`, …) when the hook fires; a `post_response` hook turns a code reply into either
a `retry` (extraction failed) or a `retry` with the review's request parameters, and a review reply into `modify` or
`end`. The engine never accumulates a conversation that reaches the model.

**What stays runner code:** the tree itself and the choice. About 170 lines (`tree.py`: node, journal, metric order,
the policy, the review's effect) plus 120 (`run.py`'s `Aide`: the plan between hooks, the handlers). That follows
the spec's principle that policy is the host's (handlers are host code); the file can't say "the best good node" or
"a random buggy leaf". What the file can't see is **which** choice was made: the host decides inside the host-values
getter, so the log has the filled text but neither the operator nor the node nor the draws. That's A2.

**The smallest spec form** for a node-built request: none new is needed for the bytes. A2 (values supplied with the
decision and logged) makes the choice visible and removes the getter trick; A1 removes the one wire stand-in.

## A1. `tool_choice` naming one tool (gap 3)

- **AIDE:** the review request has `tool_choice: {"type": "function", "function": {"name": "submit_review"}}`.
- **Fausth 0.7.5:** §9.5 `tool_choice` is `auto`, `none` or `required`.
- **Stand-in:** the request offers only `submit_review` (`request.tools`), the engine says `required`, and
  `wire.py` writes the named form. With one tool offered they mean the same, but the bytes differ by adapter.
- **Proposal:** `tool_choice: {tool: <declared id>}` in a `request` object; the id must be among the request's
  tools; the Chat Completions adapter sends `{"type":"function","function":{"name":…}}`, Responses
  `{"type":"function","name":…}`, Anthropic `{"type":"tool","name":…}`.
- **Recurs:** likely browser-use (structured output by a forced function) and any harness that uses a function as a
  response format.

## A2. Values given with a decision, and logged (gaps 1, 8)

- **AIDE:** what the next request shows depends on a choice made then (operator, node, the coin, the shuffle).
- **Fausth 0.7.5:** host values are read when a hook fires (§2.1), before its handler runs; the handler can choose
  among `with` texts but can't give values of its own, so the choice has to happen in the getter, out of the log.
- **Stand-in:** `Aide.host_values()` runs the search policy lazily and stores the plan; `aide_node` reads it.
- **Proposal:** a `values` member on a `replace_context` (and `continue`/`add_context`) decision: a map of names to
  strings that fills `${NAME}` in the decision's own `text`/`system`/`messages`, logged with the decision. The
  handler returns `{replace_context: {messages: [], system: "<template>", values: {PARENT_CODE: …}}}`; the hook's
  `with` keeps the templates; the log shows which template and which values (and, if the host adds them, the node id
  and the draws as a `note`).
- **Recurs:** any harness whose context is rebuilt from a store each turn (pine's event payloads, Open Deep
  Research's per-node prompts, by the pilot's description).

## A3. A run without a user message (gap 2)

- **AIDE:** no request has a user message; the task is part of the system text.
- **Fausth 0.7.5:** a run starts from the task as a user message; the first `pre_request` replaces it.
- **Stand-in:** `replace_context` with `messages: []` before every request. Works; the log carries a user message
  the model never saw.
- **Proposal:** a run's start may be `system`-only (`session_start` with no user message, or `user_message: none` on
  the run), so a harness that builds its whole request in `pre_request` doesn't need a message to discard. Small;
  maybe not worth a spec change.

## A4. A model per request (gap 14; not exercised)

- **AIDE:** `agent.code.model` and `agent.feedback.model` can differ (the defaults do: `o4-mini`, `gpt-4.1-mini`).
- **Fausth 0.7.5:** the model is the host's; `request` has no `model`.
- **Stand-in:** one model in the run (both set to `kit.glm-5.3-flash`). If a run sets two, `wire.py` would take the
  model from the request's kind (a review has `tools`).
- **Proposal:** none until a run needs it; if so, `request.model` (an alias the host resolves), like the Hermes title
  binding's per-binding model.

## Not proposed

- Temperature (gap 9): §9.5 leaves sampling to the host, as for Trae Agent.
- The policy itself (gap 1), extraction (4), the sandbox (5), the review's reading (6), the preview (7), retries
  (10): host code by design.
