# Goose 1.61.1: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-5 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (Round 5). Gap numbers are `NOTES.md`'s.

Nothing here is decided. "Recurs" names the other entries with the same need.

What 0.7 and 0.7.2 already cover for Goose, with no stand-in: the turn context as an unwrapped user message filled
when the hook fires (`wrap: false`, `${NAME}` and line blocks in `with`), the in-thread compaction request built from
the `pre_request` input's `system`, `tools` and `context`, the replacement as a `messages` list, the new system
prompt after subdirectory hints (`replace_context` with `system`), name recovery (`post_response` `modify`), argument
repair and coercion (`pre_check` `modify`, `shown: modified`), the recovery nudges (`stop` `continue`, `wrap: false`),
the end after spent retries (`post_response` `end`).

## GO1. Unwrapped user messages that join their neighbours (gap 1)

- **Goose:** at request time adjacent user messages become one, joined with `"\n"`: the task and the first
  `<turn-context>`, the task and the turn context after a compaction, "The model returned an empty response. Try
  again." after them. A thinking-only reply between two user messages keeps them apart.
- **Fausth 0.7.2:** an unwrapped text (`wrap: false`) is a message of its own, never merged; wrapped user-role
  contributions merge with `"\n\n"` (§9.3).
- **Stand-in:** the wire merges adjacent user messages with `"\n"` (with the thinking-only barrier).
- **Proposal:** `wrap: false` takes a companion `join: "<separator>"` on `add_context`, `continue`, `retry` texts and
  new `messages` items: the text joins the preceding user message with that separator instead of standing alone
  (rendered as one message, so a neutral request shows what the model sees). Default: alone, as now.
- **Recurs:** omp OM1 (a context message leading the next user message), Kilo K1 and MiMo M1 (parts of one user
  message); Kimi Code joins user-origin messages in its projector.

## GO2. Results in the order the calls finished (gap 2)

- **Goose:** parallel calls run concurrently; each result is written when its call finishes; unknown-tool answers
  come before them, unparseable calls' answers after them.
- **Stand-in:** the wire orders a reply's tool messages as the recording has them (live: call order).
- **Proposal:** G3's log-order rendering (tool messages in the order their `tool_result` entries were logged), with
  the host logging results as they finish; or GC1's `order` member on `post_response` `modify`.
- **Recurs:** Grok G3, Gemini CLI GC1, OpenHands OH5.

## GO3. Argument text as serde_json writes it (gap 3)

- **Goose:** earlier calls go back as `serde_json::to_string` of the arguments it parsed (crate 1.0.154 with
  `preserve_order`): members in the model's order, only `"`, `\` and control characters escaped (as `model_order`),
  but numbers as Rust writes them: `1e2` → `100.0`, `2.0` stays `2.0`, `-0.0` stays, `12345678901234567890` stays
  exact, `1e21` → `1e+21`. `model_order` writes `100`, `2`, `0`, `12345678901234567000`.
- **Stand-in:** `argument_text: model_order` in the file; the wire writes serde_json's text per call.
- **Proposal:** a fourth closed form `serde_json`: integers without `.`/`e` exact (as `sorted_ascii` reads them), other
  numbers as Rust's shortest round-trip with `.0` when integral and `e+`/`e-` exponents from 1e16 / below 1e-5 as
  serde_json's `ryu` formatting does, strings and order as `model_order`. Or fold it with OH2's `python_dumps` into a
  parameterised form if the review prefers fewer names.
- **Recurs:** OpenHands OH2 (Python's `json.dumps`), Cline CL3, Prime Agent P4 (repaired text shown).

## GO4. A fixed name and arguments for calls the harness can't use (gap 4)

- **Goose:** a call whose arguments don't parse, aren't an object, or were cut at the output limit is answered with
  its error and shown in later requests as `{"name": "unparseable_tool_call", "arguments": "{}"}`.
- **Fausth 0.7.2:** a `malformed` call keeps its name and goes back with `{}` (§9.4).
- **Stand-in:** the wire renames such calls.
- **Proposal:** a `texts` member `malformed_name` (default: the model's name): the name a `malformed` call shows in
  later requests. A `post_response` `modify` can't do it: renaming to an undeclared tool turns the call into an
  unknown-tool call.
- **Recurs:** MiMo M2 (the hidden `invalid` tool), OpenCode O1.

## GO5. No schema check (gap 6)

- **Goose:** tools deserialise their arguments with serde; failures are the tools' own texts.
- **Stand-in:** host `reasons()` with the recorded text.
- **Proposal:** X4's `check_arguments: none` (the binding gets the arguments as they are and answers in its own words).
- **Recurs:** X4, D1, M5, Cline, OpenHands OH3, MiMo, omp OM2, Prime Agent P5.

## GO6. A new system prompt without restating the conversation (gap 10)

- **Goose:** after a call into a subfolder with an AGENTS.md, later system prompts end with `### Subdirectory Hints
  (<folder>)` and the file.
- **Stand-in:** `replace_context` with a `messages` list that keeps every message by index, plus `system`.
- **Proposal:** a `pre_request` decision `set_system` with `system` only (chains like `add_context`, so the hooks after
  it still run); today a `replace_context` ends the chain.
- **Recurs:** Hermes (a new system prompt after compacting), Aider A1 (re-rendered every request).
- **Fausth 0.7.5 (review 5):** a `pre_request` chain goes on after a `replace_context` (§5.2), so hooks after
  `goose-hints` (and after `goose-compact`) would still run; `set_system` itself isn't adopted (the stand-in stays).

## GO7. Attempts that never reach the engine (gap 11)

- **Goose:** the same body up to four times after an HTTP error (not after 401–403 or a context-length error), and a
  stream that fails before its first item again.
- **Stand-in:** host retries, unlogged.
- **Proposal:** G10's `attempt` entry.
- **Recurs:** Grok G10, DeepSeek DS6, Cline, Kilo, MiMo, omp.

## GO8. Whether a result failed (gap 9)

- **Goose:** an empty reply right after tool results ends the run only if none of them failed (`is_error`).
- **Stand-in:** replay asks the recording; live assumes success.
- **Proposal:** GC5's `ok: false` on failed tool messages in the neutral request (and in the `stop` hook's `context`).
- **Recurs:** Gemini CLI GC5, Kilo K4, Prime Agent P6.
