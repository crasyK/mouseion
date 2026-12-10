# Stagehand 4.5.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question of the round: does a browser SDK's loop need anything Fausth can't express?

**No, for the bytes** (11 of 11 recordings token- and wire-identical, static check ALL OK). v4 has no loop: each
primitive is one or two one-shot structured calls. The form is AIDE's with a user message: a `pre_request` hook
answers `replace_context {system, messages: [{role: user, text}]}` with texts from its `with`, filled with host
values; a `post_response` hook answers `retry` for the primitive's next call or `allow`. What stays runner code
(~120 lines of `run.ts`'s `Replay`): which call comes next (a read extraction, a resolvable two-step action), the
JSON-schema reading of replies, and the response format on the wire. Two of these recur across entries (S1, S2).

## S1. A response format in the request parameters (gap 3)

- **Stagehand:** every request carries `response_format: {type: json_schema, json_schema: {schema, strict: true,
  name}}` (Act, Observation, Extraction, Metadata).
- **Fausth 0.7.5:** §9.5 has `max_tokens`, `reasoning_effort`, `tool_choice`, `tools`; §13.1 leaves "a JSON
  `response_format`" to the host.
- **Stand-in:** `wire.ts body` adds it per call kind; the schema is host code (`SCHEMAS`, `extractSchema`).
- **Proposal:** `response_format: {name, schema, strict?}` in a `request` object (and so in a `retry`'s `request`),
  the schema a JSON Schema the file holds (or `${NAME}`-filled), rendered by each adapter (Chat Completions
  `json_schema`, Responses `text.format`, Anthropic a forced tool or `output_format`). Then the four schemas would sit
  in the file with the texts, and the `reply` hook's `retry` could carry the next call's format.
- **Recurs:** Open Deep Research (D3, the existing ledger row "Structured output by a response format"), Hermes's
  title (a JSON `response_format`, §13.1), AIDE (A1, the tool-shaped cousin).

## S2. Reading a structured reply (gap 4)

- **Stagehand:** the reply text must parse as JSON and pass the schema (types, required, enum, pattern, strict or
  loose objects); zod reorders members; a failure throws and ends the primitive.
- **Fausth 0.7.5:** a text reply is text; checks exist for tool arguments (§8, `check_arguments`), not for replies.
- **Stand-in:** the `reply` handler parses and checks (`wire.readReply`) and answers `allow` on a failure.
- **Proposal (small):** with S1, the engine could check the reply against the request's `response_format` as it
  checks arguments against a tool's schema, put the parsed value in the `post_response` input (`reply.output`) and an
  `invalid_output` flag, and let the hook decide (`retry`, `end`, `allow`). Member order and number formatting of the
  parsed value would stay the host's (zod's order isn't JSON Schema's).
- **Recurs:** Open Deep Research (its `post_response` check and retry), AIDE (reading `submit_review`'s arguments).

## Fits as is

- A turn whose message never reaches the model (each primitive) and every request built afresh: `replace_context`
  with `system` and `messages` (0.7.2).
- Values made from the previous reply (`${PREVIOUS_ACTION}`, `${EXTRACTED}`): host values read when the hook fires;
  AIDE's A2 (values given with a decision and logged) would make them visible in the log instead of the host's state.
- No sampling, no effort, no tools: `request: {tools: []}`.

## Custom or host-side

- The script (the user's), the world (snapshot, xpath map, actions), the tree diff, the extract schema's zod round
  trips, the AI SDK's retries, the callback's choices (`research/stagehand-versions/wrapper.md`).
