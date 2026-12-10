# DeerFlow 2.2.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.6**. The user's rule: spec changes are collected per harness, not applied; the cross-harness
view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a LangGraph agent with a middleware stack (summaries, externalized outputs, an artifact registry)?

**Yes, with 0.7.6's forms, and the bytes match** (11 direct recordings token- and wire-identical, every request
byte-identical, with 9 summaries, 18 externalized outputs and their handles, and a skill read; the static check ALL OK
on 11 offline runs of the first job). The loop is Fausth's; the
middlewares that change what the model sees become three hooks: `post_tool` replace (`wrap: false`) for the tool
output budget, `pre_request` `replace_context` (a transient user message, kept messages by index, a changed system
prompt) for summaries and the durable context, and `post_response` `end` for the recursion limit. The summary request
is a launched run (`harness_binding`, `summary.yaml`).

What stays runner code: DeerFlow's token estimate, cutoff and chunking for summaries, the preview and synopsis of
externalized outputs, the artifact registry and its handles, the active-skills capture, the sanitizer, the search
client's paging.

## D1. A token count that isn't the engine's (gap 1)

- **DeerFlow:** the summary trigger is LangChain's `count_tokens_approximately` (characters / 4, 3 per message, the
  calls' `repr`), scaled by the last reply's reported total (factor clamped to [1, 1.25]), over DeerFlow's state
  (the summary counted as a user message), at 32000.
- **Fausth 0.7.6:** `when: {tokens}` holds at the engine's count of the conversation.
- **Stand-in:** `df_context` counts and decides; the hook runs every request.
- **Proposal:** none. A harness-defined counter is runner code; the earlier rows (pi, OpenCode, Hermes) keep their
  counts in handlers too.

## D2. Ids made by the framework seed what the model sees (gap 2)

- **DeerFlow:** an artifact handle is `art_` + sha256(thread id, tool call id, call index, ordinal, the tool message's
  uuid4 id)[:8]; the registry shows the handles in the durable-context message.
- **Fausth 0.7.6:** messages have no ids of their own; host values hold anything else.
- **Stand-in:** the launcher logs the thread id and every message id (`state` lines); the runner reads them.
- **Proposal:** none: random ids are the world's, as the clock is.

## D3. A step limit that isn't a call count (gap 3)

- **DeerFlow:** LangGraph's `recursion_limit` (100) counts super-steps: 6 before the first model call, 14 per call
  with this middleware stack; the 7th call's step reaches it, its calls never run, the run ends with an error.
- **Fausth 0.7.6:** `post_response` `end` with a count condition.
- **Stand-in:** `df_recursion` ends at model call 7 (the count for this stack, stated in `with`).
- **Proposal:** none; another stack (subagents, plan mode) would change the 14.

## D4. Wire details (gap 4)

- **DeerFlow:** `name: "user-input"` on the question's message; `tool_stream: true` and
  `thinking: {type: enabled, clear_thinking: true}` in the body (the GLM profile's `extra_body`).
- **Fausth 0.7.6:** no `name` on messages; no provider body fields.
- **Stand-in:** `wire.py`.
- **Proposal:** none new: the same as the earlier wire rows (provider fields stay in the adapters).
