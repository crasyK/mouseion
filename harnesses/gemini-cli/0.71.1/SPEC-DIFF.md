# Gemini CLI 0.71.1: what Fausth would need (collected, not applied)

The user's rule (2026-11-25): spec changes are collected per harness and decided at the round's review. Against Fausth
**0.7.2**. Items GC1–GC9; `NOTES.md` has the gap table they come from. Earlier rows in `docs/gaps.md` named where an
item adds to them.

## GC1. A result order that isn't the call order (adds to Grok Build G3)

Gemini CLI's scheduler sorts a reply's calls so that `update_topic` runs first (`scheduler.ts` `_startBatch`) and
writes the results in that order; the model turn keeps the calls in the model's order. Fausth renders tool messages in
call order (§9.3), and a `post_response` `modify` that reorders the calls reorders the shown model turn too.

- **Stand-in:** the wire sorts each turn's results with Gemini CLI's comparator.
- **Proposal:** a `post_response` `modify` member `order` (call ids): the order the calls run and their results are
  written, while `calls` keeps what the reply shows. Grok Build's completion order (G3) is the same need decided at
  run time: logging results as they arrive and rendering in log order would cover both.

## GC2. Rewriting earlier tool results, persistently (adds to Grok Build G7, DeepSeek Harness DS3)

At the start of every turn Gemini CLI rewrites its stored history: tool outputs beyond a protected window of 50,000
estimated tokens are **masked** (replaced by a preview and the path of a file the output was saved to, named with a
`Math.random()` suffix) once 30,000 more tokens are prunable, and once the history passes 256 KB every result older
than the newest three tool turns is **collapsed** to 2,048 bytes. Both persist: later requests show the rewritten
results.

- **Stand-in:** the wire ports both and keeps the rewritten responses by call id; a replay takes the random suffix and
  the session folder from the recording.
- **Proposal:** a `pre_request` decision `rewrite: [{call_id, text}]` that replaces earlier tool messages for this and
  later requests (logged, so the log stays the only state), with the rewriting rule in a handler; the random part is
  a host value of the hook. Now three harnesses rewrite earlier results (Grok Build per request, DeepSeek Harness at a
  compaction, Gemini CLI persistently).

## GC3. A message in one request only (adds to fx F6, Qwen Q1)

A retried turn's nudge (`[System: You previously generated thoughts …]`) is appended to the re-sent request only, after
a synthetic model turn `[Tool execution completed.]` when the last content holds function responses; the stored
history never has either.

- **Stand-in:** the `retry` adds them (`replace_context` `messages` with a new assistant item, unwrapped `text`); the
  next turn's `pre_request` hook removes them with `replace_context` `messages` (every other message kept).
- **Proposal:** Q1's `volatile: true` on a `retry`'s `text` and on new `messages` items: rendered in the next request
  only. Three harnesses now.

## GC4. A host-computed part of the unknown-tool text (adds to Grok Build G5, Qwen Q7)

`Tool "x" not found. Did you mean one of: "update_topic", "list_directory", "read_file"?`: the suggestion is the three
declared names nearest by Levenshtein distance.

- **Stand-in:** `unknown_tool: 'Tool "{tool}" not found.'`; the wire appends the suggestion.
- **Proposal:** `{host}` in `unknown_tool` (Q7's), filled by an optional host callback as `reasons` is for
  `invalid_arguments` (§8.1).

## GC5. A failed result as a member, not a text

Gemini CLI writes `functionResponse.response` as `{"output": …}` or `{"error": …}`. The neutral request's tool message
carries only the rendered text (§9), so an adapter can't tell a failure from a success whose text happens to be
`{"error":"…"}`.

- **Stand-in:** the default `tool_error` (canonical `{"error": …}`) and the host's record of which calls it answered
  `ok: true`.
- **Proposal:** `ok: false` on a failed call's tool message in the neutral request (§9), so adapters for APIs with a
  structured error (Gemini's `response.error`, Anthropic's `is_error`) render it without host state.

## GC6. Request parameters that change with the turn

The first turn's request is configured by Harbor's alias, later turns' by the resolved model's config (different
`generationConfig` unless the settings align them). Fausth's neutral request carries no parameters (by design: §9,
§13 host side).

- **Stand-in:** the wire's profile table.
- **Proposal:** none; recorded as a host matter. If a later harness changes parameters per turn in a way a file
  should own, a `params` member on `pre_request` decisions would be the place.

## GC7. Side requests that carry the raw history to another model

The LLM loop check sends the last 20 stored contents (internal `<tool>__<id>` ids, no signatures, masked outputs) to
`gemini-3-flash-preview` with its own system prompt and a JSON response schema; the web tools send the main system
instruction with a hosted tool. A §13.1 launched run gets one user message, so it can't express either.

- **Stand-in:** the host builds them (texts, schedule and generation config in the file's `with`).
- **Proposal:** none yet. If side requests with a history recur, a binding kind "request" (the hook input's `system`,
  `tools`, `context` plus the hook's texts, sent to a named model, answer handed to the handler) would let the file
  name them; the model name per binding is the open item of the research's proposal (§13.1 bindings carrying
  `model`).

## GC8. Tool schemas that name draft-07 (adds to Kimi K1, Grok Build G8)

activate_skill's schema ends with `"$schema": "http://json-schema.org/draft-07/schema#"` (the only one of 15).

- **Stand-in:** left out of the file, put back last by the wire.
- **Proposal:** K1's (accept the draft-07 URI where the keywords used mean the same). Four harnesses now.

## GC9. A model-facing tool bound to a sub-agent the file names (adds to Kimi K5, fx gap 11, Code Puppy PU6)

`invoke_agent(agent_name, prompt)` runs a fixed profile chosen by name: the `generalist` (LocalAgentExecutor: the main
prompt rendered non-interactive without topic narration, plus the skills, the environment context and the
`complete_task` rules; the main tools without update_topic and invoke_agent, plus `complete_task`; the prompt as its
only user message; a successful `complete_task` ends it, and invoke_agent's result is `Subagent 'generalist'
finished.\nTermination Reason: GOAL\nResult:\n<JSON of the result>`). Found in recording run 1 (cobol-modernization,
12 requests between the main loop's 51st and 52nd).

- **Stand-in:** `generalist.yaml` (built from harness.yaml and the sources by `checks/build_generalist.py`), launched by
  the runner's invoke_agent binding (§13.1) with the launching host's values (the workspace tree read again at
  launch, as getDirectoryContextString does: §2.1 already says a handed harness is filled when launched); its end is a
  `post_tool` `end` on complete_task. The model hands a name, not a harness, so the file doesn't say which harness the
  name launches and the main `harness_hash` doesn't cover it.
- **Proposal:** K5's (a `with` member on `tools` entries naming the profiles' harnesses, so the calling file names its
  sub-agents and its hash covers them). Four harnesses now.

## Not proposed

- The generateContent wire itself (coalesced roles, the SDK's member orders, synthetic thought signatures, thoughts
  dropped): an adapter's business, like Codex's Responses wire.
- Loop detection on the stream's chunks: the handler keeps the chunks from the host's reply; the hook input has the
  whole reply, which is enough for the tool-call rule and, with the host's chunks, for the content rule.
