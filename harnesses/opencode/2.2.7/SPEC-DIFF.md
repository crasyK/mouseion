# OpenCode 2.2.7: what Fausth would need (spec diff)

Against Fausth **0.6.1** (`docs/spec-v0.6.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-1 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; Hermes's items
are `harnesses/hermes/0.22.6/SPEC-DIFF.md` D1–D8.

Nothing here is decided. "Recurs" names the other entries with the same need.

## O1. Tool-name aliases (gap 3)

- **OpenCode:** a call of a tool it doesn't have but knows by another harness's name (`bash`; the only alias in
  2.2.7) runs as the real tool (`shell`); the result gets `\n\nThere is no "bash" tool, so this ran as "shell". Call
  "shell" directly.` appended (on a failure, appended to the error message); later requests show the call as `bash`.
- **Fausth 0.6:** a call is rendered with the name the model gave; a name that isn't in `tools` is answered with
  `unknown_tool`, no hook, no binding (§8 step 3.4).
- **Stand-in:** none (the replay reports a difference). A possible one, not used: declare `bash` as a tool and have the
  adapter leave it out of `tools` (the adapter would change the offered set, which §9 doesn't allow).
- **Proposal:** a per-tool member `aliases: [<name>, …]` (names that are never offered; a call by one runs this tool
  and keeps the alias in the log and the request) and an engine text `alias_note` with placeholders `called` and
  `tool`, appended to the result after `"\n\n"`; or O2's `pre_check` with a `tool` member in `modify`.
- **Recurs:** Hermes repairs mistyped names (`repair_tool_name`, D3). Two harnesses rename calls before running them.

## O2. Arguments repaired before checking, for execution only (gap 4)

**Fausth 0.7 (the user, 2026-11-26): adopted** as `pre_check` with `shown: model` (§5.4). Ported: the hook `repair`
and `repair.ts` (NOTES.md, "On Fausth 0.7").

- **OpenCode:** before validating, `tool-input-repair` coerces string numbers and booleans, parses stringified
  objects and arrays, drops unknown keys of closed objects and optional `null`/`{}` placeholders. The repaired value
  runs; the model's own text is what later requests show (`"offset":"2"` stays).
- **Fausth 0.6:** validates the model's arguments first; `pre_tool` `modify` runs after the check and its arguments
  are what the log and the request show (§5.4, §9.4).
- **Stand-in:** `run.ts` `reasons` returns OpenCode's recorded result for a call the engine finds invalid, with
  `invalid_arguments: "{reasons}"`: tokens match in replay; the log calls a failed call what OpenCode ran.
- **Proposal:** Hermes D2's `pre_check` event (before the schema check, decision `modify` with `args`), plus one
  member saying which text the model is shown afterwards: `shown: model` (OpenCode: the model's text stays the
  argument text) or `shown: modified` (Hermes: the repaired text, optionally `args_text`). The log keeps both.
- **Recurs:** pi gap 4 (repairs before checking), Hermes D1/D2. **Three harnesses.**

## O3. Engine texts with JSON-escaped values, and the host's text for every engine failure (gap 5)

- **OpenCode:** every failure is a JSON envelope, `{"error":{"type":"tool.execution","message":"No tool named
  \"<name>\" is currently available. …"},"content":[]}`; the unparseable-arguments text carries an excerpt of the raw
  text and its length (`Input excerpt (first 21 of 21 characters):\n{"command": "echo hi"`), the schema-failure text
  its validator's messages and the (repaired) arguments pretty-printed. A tool it knows but didn't offer gets another
  message (`Tool is not available for this request: <name>`).
- **Fausth 0.6:** templates fill values unescaped (§8.2), so a value inside a JSON string (`"`, `\`, control
  characters) breaks the envelope; only `reasons` can come from the host (§8.1); `unknown_tool` and
  `malformed_arguments` have no host value apart from `parse_error`.
- **Stand-in:** `reasons` and `error` carry the whole envelope; for unparseable arguments the host puts the envelope
  in the call's `parse_error` and `malformed_arguments: "{parse_error}"` (it is not a parse error). `unknown_tool`
  is exact for names without characters JSON escapes.
- **Proposal:** (a) every placeholder gets a `_json` form that writes its value as the body of a JSON string
  (`{tool_json}`, `{text_json}`, …: `"` `\` and control characters escaped as `JSON.stringify` does, the quotes
  left out); (b) generalise §8.1: the host MAY supply the text of any engine failure (unknown tool, unparseable
  arguments, invalid arguments), used for that placeholder (`{host_text}`), the template's rules otherwise.
- **Recurs:** Hermes words its unknown-tool text with a sorted list of tools and its JSON error with CPython's
  message (host-supplied in effect); pi needed host reasons (§8.1). Escaping is OpenCode's alone so far.

## O4. A hook's user text without the wrapper (gap 9, with O5)

- **OpenCode:** adds user-role text the model reads as it is: mid-run instruction updates (`<system-update>\nToday's
  date is now: …\n</system-update>`, appended to the previous user message with `"\n"` or sent alone), `Instructions
  from: …` when `read` finds a nested AGENTS.md, a background shell's completion, the two continuation messages
  (O5).
- **Fausth 0.6:** a hook's text reaches the model inside `<hook …>…</hook>` (§9.2); only `replace_context` has
  `wrap: false`.
- **Stand-in:** none.
- **Proposal:** `wrap: false` also on `add_context` (rendered as the text itself where the wrapper would be) and on
  `continue`. The hook entry keeps `wrap` as for `replace_context` (§7).
- **Recurs:** pi's compaction summary needed `wrap: false` (0.6). New for `add_context`.

## O5. Asking again after a failed or cut-off reply (gap 10)

**Fausth 0.7 (the user, 2026-11-26): adopted** as `post_response` (`retry` with `text`, `keep_reply`, a
`replace_context`; the response's `finish` and `failure`, §14). Not built in the port: OpenCode's continuation and
overflow paths had no stand-in and never came up in the recordings.

- **OpenCode:** after a stream that broke mid-output it drops nothing, adds `The previous response was interrupted.
  Continue from where you left off without repeating completed content.` as a user message and asks again; after a
  `length` finish, `Your last response hit the output token limit (stop reason: length). Do not apologize, recap, or
  repeat yourself. Break the remaining work into smaller pieces.`; after a provider's context-overflow rejection, it
  compacts and asks again (once per step). Identical retries after 5xx/429 are the host's.
- **Fausth 0.6:** no event between the response and its calls; a step can't be asked again.
- **Stand-in:** identical retries in the host (live) and in the replay's comparison; the rest none.
- **Proposal:** Hermes D3's `post_response` (decisions `allow`, `modify`, `retry` with optional `text`, `end`), with
  `retry` keeping or dropping the reply (`keep_reply: true` for OpenCode's continuation, which leaves the partial reply
  in the conversation) and its `text` subject to O4's `wrap`. A provider rejection reaches it as a response with an
  error, so compaction-and-retry is a `post_response` handler returning `replace_context` plus `retry`.
- **Recurs:** Hermes D3, pi's compact-and-retry (spec 0.6 Appendix B, open point 3). **Three harnesses.**

## O6. The whole request in the `pre_request` input (gap 7)

- **OpenCode:** the summary request is the request that would have gone out (same system message, same tools, same
  messages) with the summary prompt appended, so it reuses the provider's prompt cache.
- **Fausth 0.6:** the hook input has `context` (the messages) and `usage`, not the system prompt or the tools (§5.3).
- **Stand-in:** the binding takes the system prompt and tools from the host's last request (`compaction.ts`
  `lastRequest`); they don't change during a run here.
- **Proposal:** `pre_request` (and `stop`) input members `system` and `tools`, the neutral request's (§9), next to
  `context`.
- **Recurs:** not yet (pi's and Hermes's summary requests bring their own system prompt and no tools).

## O7. Include, host values (gaps 6; authoring)

**Fausth 0.7 (the user, 2026-11-26): host values adopted** (§2.1, also in tool descriptions); ported. `$include`
waits for review 2.

- `{$include: title.yaml}`: Hermes D7. **Two harnesses** now.
- Host values in the prompt and in a tool description (`${YEAR}` in websearch's): Hermes D6, pi gap 6. **Three
  harnesses.** New here: a host value in a tool description, not only the prompt.

## None needed (recorded)

- **The title at turn start** fits §4/§13.1 as is: a `user_prompt` hook launching a run in the background. Its model,
  effort and the fallback to another model after a failure are request parameters of the launched run's host
  (§13.1 allows them). If several harnesses name a different model for a side run, a `model` member for a launched run
  could become spec; for now it is host configuration.
- **Compaction's result** fits `replace_context` with `keep: 0` and `wrap: false` (0.6) exactly.

## Custom, not spec (stay in the runner)

- Wire details (gap 8): key order, `store`, the output limit by provider id, `strict: false`, `null` content, the
  whitespace rule, reasoning under its streamed field on every turn, the 40-character id cut.
- The stream reader (OpenCode's rules for finish, ids, reasoning fields).
- The `{"value": …}` storage of non-object arguments (host, before the engine).
