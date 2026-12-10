# MiniMax Code (mcode) 0.7.10: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-7 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (Round 7). Gap numbers are `NOTES.md`'s.

Nothing here is decided. "Recurs" names the other entries with the same need. Most of what mcode does needs nothing
new: the catalog before the task (`session_start` `message`), the task inside a reminder (`user_prompt` `replace` with
`${NAME}` in `with`), messages of their own between steps (`wrap: false`), compaction from the hook input's request
(`system`, `tools`, `context`) with a `messages` list, and the reply verdicts (`post_response` `end`) are all 0.7.2.

## MM1. A keyed probe on another API path before the first request (gap 9)

- **mcode:** once per process, beside its first chat request, `POST {base}/responses/input_tokens` with the developer
  prompt and `"."` as OpenAI Responses input (a token count of the fixed prefix); a Chat-only server answers 404 and
  nothing changes.
- **Fausth 0.7.2:** requests are the model calls the engine makes; a probe is the host's business.
- **Stand-in:** the runner builds the probe from the file's prompt and compares it with the recorded one byte for
  byte; the recorder forwards it as is.
- **Proposal:** none in the spec (wire); a `probes` list in Mouseion's run manifest so `tools/verify.py` counts them.
- **Recurs:** Claude Code's `HEAD <base>`, Hermes's probes, Muse Code's catalog GET: a Mouseion convention, not a
  spec need.

## MM2. Context messages a compaction moves (gap 6)

- **mcode:** before a compaction the catalog (a context message) comes first; after it the summary comes first, then
  the catalog, then a session-id reminder.
- **Fausth 0.7.2:** context messages stay in front of the conversation; a `messages` list can't put an item before
  them.
- **Stand-in:** `replace_context` `messages` = summary + session-id reminder; the wire moves the summary before the
  catalog when the conversation starts with one.
- **Proposal:** Copilot CP1's `{context: <group>}` item in a `messages` list (the context message placed there instead
  of in front), with ZCode ZC1's `context` member. mcode needs only the placement.
- **Recurs:** ZCode ZC1, Copilot CP1, omp OM1, Factory Droid DR2, Muse Code MU4: the sixth harness.

## MM3. User messages as strings beside one-part lists (gap 18)

- **mcode:** the catalog and the runaway guard's steer messages go as `content: "<text>"`; the task, notices, todo
  reminders and every compaction text as `content: [{"type": "text", "text": …}]`. The bytes differ; the tokens
  likely don't.
- **Fausth 0.7.2:** a user message is text; its JSON form is the adapter's.
- **Stand-in:** the wire decides by text (the guard's templates are in the file).
- **Proposal:** none (wire); if more harnesses need it, a rendering hint on `add_context` (`form: parts`).
  **Custom** so far.

## MM4. The argument text of a host-side parse (gap 8)

- **mcode:** earlier calls go back as `JSON.stringify` of pi-ai's parseStreamingJson of the model's text: repaired
  escapes, truncated text completed (`{"path": "a"` → `{"path":"a"}`), text that isn't JSON as `{}`, an integer beyond
  2^53 as a string of its digits. The call also runs with those arguments.
- **Fausth 0.7.2:** `model_order` of `args`; a `pre_check` `modify` with `shown: modified` could carry a repair.
- **Stand-in:** the host's parser hands the engine the parsed arguments without `raw`, so `model_order` of them is
  mcode's text (as dsh and OpenCode's entries do).
- **Proposal:** none needed; if review 7 wants the model's text in the log, `raw` plus a `pre_check` `modify`
  (`shown: modified`) expresses it with today's spec.
- **Recurs:** dsh (gap 8), the "Repair arguments before the schema check" row.

## MM5. Attempts that never reach the engine (gap 7)

- **mcode:** any failure before output (HTTP error, error frame, broken stream, an empty reply) is sent again
  unchanged, at most 10 times within 300 s; a failure after output ends the run.
- **Fausth 0.7.2:** a failed response is one `assistant` entry; retrying is the host's.
- **Stand-in:** the runner's replayer treats an identical next request as a retry; live implements the policy.
- **Proposal:** Grok G10's `attempt` entry (the failed attempts logged, not rendered).
- **Recurs:** Grok G10, ZCode (gap 15) and the "attempts" rows: the twelfth harness.

## MM6. Step messages from rules over the view (gaps 14–16)

- **mcode:** the runaway guard (exact repeats, error families, unchanged progress, polling; once per turn) and a todo
  cadence (every ten iterations while items are open) add a message after a step's results; background tasks add a
  finished notice.
- **Fausth 0.7.2:** `pre_request` `add_context` with `wrap: false` places them; the rules are the handler's.
- **Stand-in:** none needed (hooks `mcode-steps-k`); the rules live in `tools.ts`, texts in the hook's `with`.
- **Proposal:** none. Covered by 0.7.2.

## MM7. Compaction shape (gap 5)

- **mcode:** the whole main request plus an instruction (text only, tools kept), then developer, summary (the reply
  trimmed inside a frame with the session folder and the task as JSON), catalog, session-id reminder; nothing kept.
- **Fausth 0.7.2:** `pre_request` input carries `system`, `tools`, `context`; `replace_context` `messages`.
- **Stand-in:** none beyond MM2.
- **Proposal:** none. Covered by 0.7.2 (with MM2).

## MM8. A JSON-quoted host value (gap 5)

- **mcode:** the summary's appendix quotes the task as `JSON.stringify(task)`.
- **Fausth 0.7.2:** host values are filled as given; the form is the name's.
- **Stand-in:** a declared name `QUERY_JSON` whose value the host gives already quoted.
- **Proposal:** dsh DS4's `CWD_JSON` generalised: a `${NAME:json}` form in §2.1 for any value.
- **Recurs:** dsh DS4, Mistral Vibe V1 (texts inside JSON).

## MM9. Sub-agents in the background by default (gap 11)

- **mcode:** `task` starts a child (explore: its own prompt, 9 tools, same model) in the background unless the model
  says otherwise; the parent gets a task id, and the result arrives as a notice; `exec` ends with the parent's final
  reply even while a child runs.
- **Fausth 0.7.2:** §13.1 bindings launch runs; a result that arrives later has no event of its own.
- **Stand-in:** not built.
- **Proposal:** Antigravity AG2's `detach: true` plus a delivered-result message (ZCode ZC4's row).
- **Recurs:** ZCode ZC4, Antigravity AG2, Crush CR4, omp OM4, Junie J5, Copilot CP5: the ninth harness.

## MM10. Either/or texts on one host fact (gap 22)

- **mcode:** whether its mcode-tools integration started decides two places at once: the prompt lists the
  `mcode-tools-master` skill or not, and the agent context carries the long mcode-tools reminder (ten lines) or a
  one-line "App access is unavailable" reminder.
- **Fausth 0.7.2:** line blocks `${if NAME}` … `${end}` keep or drop lines; there is no else.
- **Stand-in:** two declared names, `MCODE_TOOLS` (`true` or `""`) and its complement `MCODE_TOOLS_OFF`, each with its
  own line block; replay reads the state from the recorded prompt.
- **Proposal:** Crush CR1's `${if !NAME}` or a `${else}` line in line blocks.
- **Recurs:** Crush CR1 (`NO_GH`), Claude Code CC6 (`GIT_CLEAN`).
