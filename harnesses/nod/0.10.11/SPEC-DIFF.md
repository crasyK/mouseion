# Nod 0.10.11: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Item numbers are `NOTES.md`'s gap table. Nothing here is decided.

## The question of this entry: an assistant server around a pi agent

**Each model call Nod makes fits 0.7.5 and the bytes match** (11 recordings, 124 of 124 requests byte-identical).
What Nod adds over pi is around the agent: a server that writes each turn's message and the owner's context from its
database, tools that appear once searched for, and small tool-less calls beside the agent (curators). Two harness
files, a 90-line wire and a 330-line runner carry it.

## N1. Request messages from the server's state (host)

- **Nod:** `prompt.ts firstInstruction()` writes each turn's message: the local time, preamble lines for the state
  (withdrawn request, approvals, confirmed actions, proactivity), `Request data (JSON):` and the request's JSON, the
  guides; steering and language-change variants mid-turn. `ownerContext()` writes the account, channels, apps and
  the memory index.
- **0.7.5:** the run's messages are the host's (`host.user()`); host values fill templates.
- **Proposal: none.** It is the deployment's input, as pine's tasks are (pine P1/P2). The port log is the world.

## N2. Deferred tools in the order they were loaded

- **Nod:** pi's tool search offers a deferred tool from the request after it was loaded, appended to the active
  tools (a companion too: nod_browser's sign_in and pay); a new turn's session lists the active ones in declaration
  order.
- **0.7.5:** `offered` as a refreshed host value sets which tools are offered; their order is member order.
- **Here:** `offered: "${LOADED_<TOOL>}"` (refreshed per request); the wire reorders by the host's activation list.
- **Proposal:** a harness-level `tool_order: activation` (a tool whose `offered` turns non-empty goes after those
  already offered; a reload or a new session's start returns to member order). Qwen Code's deferred tools (Q6) are
  the same family; their order didn't matter there because they are never offered.

## N3. A context message in front of a later turn's message, when it changed

- **Nod:** the owner context goes after the first message; at a later turn, if it differs from the last copy in the
  conversation, a new copy is sent before the turn's message (pi `sendCustomMessage` before `prompt`).
- **0.7.5:** an unwrapped `user_prompt` `add_context` comes after the message; `lead` makes it a part of the message,
  not a message of its own; `when` has no "value changed" condition.
- **Here:** first turn `core_context` (`when: {count: fired, max: 0}`); later turns a `pre_request` handler answers
  `replace_context` with `messages` (every message kept, the copy inserted before the last).
- **Proposal:** `before: true` on an unwrapped `user_prompt` `add_context` (a message of its own before the user's),
  and `when: {changed: <with member>}` (fires when the filled text differs from the last time it fired); pine P4
  asked for the same condition.

## N4–N8 (fit 0.7.5 or host-side)

- **N4** send_message's `prepareArguments` (the card set aside before pi's check, checked by the tool): `pre_check`
  `modify` `shown: model`. Covered.
- **N5** curators: one tool-less call per logged task, a string message: its own harness file; parallel calls matched
  by content in the replay. None.
- **N6** OpenRouter's `reasoning_details` replayed as pi-ai merges them: the wire, as pine's (fx F3's
  `reasoning_replay_fields: as_received` would cover it).
- **N7** chat turns at a lighter effort than selected: request parameters. None.
- **N8** a curator request Nod abandoned (client disconnected) before its answer: the replay compares it and ends
  that call's run. None (a replay note).
