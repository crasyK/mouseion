# browser-use 1.0.12: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question of this entry: action as code, a library loop, a post-run judge

**The conversation fits 0.7.5 and the bytes match** (static check ALL OK): one prompt, a context message, three
tools, a `pre_request` budget hook, a `post_response` text hook, compaction through `replace_context`. What browser-use
adds over a terminal agent is not in the conversation's shape but around it: the tool is a REPL whose raw answers
the host must log (decision 32, the world log), the loop's framework (Pydantic AI) re-serializes arguments and
decides the end after a step's calls, the delivery turn narrows the request from a `pre_request` hook, and two kinds
of request happen outside the turn loop (the compaction summary, the judge after the run). The runner carries those
in about 1,000 lines (`pai.py` mirrors Pydantic AI's history so the wire can be rendered and checked).

## B1. `${NAME:json_ascii}` (gap 1)

- **browser-use:** the workspace message writes `json.dumps(str(path))`: non-ASCII as `\uXXXX`. Also the checkpoint
  (`json.dumps` of the archive path, the summary and the user texts).
- **0.7.5:** `${NAME:json}` escapes `"`, `\` and controls only (canonical form, §1).
- **Proposal:** a second filter, `${NAME:json_ascii}`, that also escapes every code point above U+007E as `\uXXXX`
  (surrogate pairs above U+FFFF), Python's `json.dumps` default. Also useful for Python harnesses that build
  prompts with `json.dumps` (Hermes's and AIDE's JSON-quoted values, if any are non-ASCII).

## B2. `argument_text: python_json` (gap 2)

- **browser-use (Pydantic AI):** an earlier call's arguments go back as `pydantic_core.to_json(args_as_dict())`:
  parsed, then compact JSON in the model's member order, raw UTF-8, Python's float forms (shortest repr; decimal for
  exponents −5..15, integral floats with `.0`, else `1.5e+16`), inf/nan → `null`, `{}` for empty arguments,
  `{"INVALID_JSON": "<raw>"}` for text that isn't a JSON object.
- **0.7.5:** three closed forms (`model_order`, `sorted_ascii`, `as_sent`, §9.4); `model_order` writes JSON
  numbers canonically, which differ for floats.
- **Proposal:** a fourth closed form, `python_json` (or a `number_forms: python` modifier on `model_order`), with
  the float rule and the two fallbacks above. Pydantic AI underlies several harnesses; the same form would serve
  any of them on Chat Completions.

## B3. `request` and `sticky` on a `pre_request` decision (gap 4)

- **browser-use:** after the step that reaches `max_steps` (or the time budget's delivery point), `BrowserLoop`
  queues `DELIVER_NOW` and from then on every request offers only `finish_from_repl`, `finish` with `tool_choice:
  required`.
- **0.7.5:** `request`/`sticky` exist on `continue` and `retry` (a reply's hooks), not on a `pre_request` hook's
  `add_context` or `allow`. The file adds the message; the host's wire narrows the tools, and the log doesn't show it.
- **Proposal:** allow `request` and `sticky` on `pre_request` decisions (`add_context`, `allow`), with the same
  merge rule as §9.5 (file `request`, then sticky ones in log order, then the latest non-sticky). The delivery turn
  then is one hook: `add_context {text: DELIVER_NOW, wrap: false, request: {tools: [finish_from_repl, finish],
  tool_choice: required}, sticky: true}`.

## B4. Compaction's summary as a logged side request (gap 5)

- **browser-use:** before a request that is due, a request of its own (system + user with the history as JSON, 12,000
  output tokens, effort low, no tools), then a checkpoint built from its reply, a random archive path and the user
  texts; on failure the full history goes out and the next request tries again.
- **0.7.5:** a `pre_request` hook can `replace_context` with the checkpoint text and `keep`, and its input has
  `system` and `tools`; the summary request itself is the host's, invisible in the log (a binding may launch
  another harness, §13.1, but its request isn't this file's).
- **Proposal:** (a) a log entry for host side requests (`side_request`: label, the neutral request, the reply's
  text and usage), so the summary, the judge and titles of other entries are in the log the replay checks; (b) a
  condition form for a character budget: `when: {chars_over: N, form: bu-pi}` is too specific; instead a
  `context_chars` value in the `pre_request` input (the JSON length of the neutral context plus the system), with
  the counting rule stated, which a `when` can compare. The archive path stays a host value.

## B5. A post-run turn on the final context (gap 6)

- **browser-use:** after the run ends, the judge resends the last request's context (projected history, instructions,
  all tools, `tool_choice: auto`) plus one user message (content parts), reads a verdict from the text, and only if
  that fails sends a separate judge request (its own system text, the whole transcript as text, a forced
  `final_result` tool).
- **0.7.5:** a `stop` hook sees `context` and `usage`; it can `continue` (another turn of the same run, which the
  judge isn't: its reply never enters the run's result) or launch another harness from a binding (§13.1).
- **Proposal:** a `stop` decision `ask` (or `after_run` hook) that sends one more request on the final context with
  added messages and its own `request` parameters, logs it as a side turn (B4's entry), and hands the reply to a
  binding; the run's end and result stay as they were. The separate judge is then a launched harness (§13.1) whose
  task the binding builds from the transcript.

## B6. Ending after a step's calls: a final output from a binding (gap 12)

- **browser-use (Pydantic AI 'graceful'):** the run ends once a response's calls are processed and an output tool
  succeeded; later output calls in the same response get "Output tool not used - a final result was already
  processed.", later function calls "Tool not executed - a final result was already processed."; a function retry
  earlier in the response makes a valid output "Output not used as the final result - addressing tool retries from
  this round first.".
- **0.7.5:** a binding's result can't say "final"; the copy ends the run from the next `pre_request` hook
  (`bu_delivered` → `end`) and the bindings write the skip texts themselves.
- **Proposal:** a result field `final: true` (the run ends after this step's calls, with `end_reason: final`), and
  engine texts `after_final_output`, `after_final_tool` for calls after it in the same response. The retry-wins rule
  stays the bindings' (it needs to know which calls asked for a retry).

## B7. Reasoning sent back in its own field, backfilled (gap 8)

- **browser-use (Pydantic AI `openai_chat_send_back_thinking_parts: 'auto'`):** thinking returns in the field it came
  in (`reasoning` or `reasoning_content`), before `content`; when exactly one field name occurs, later tool-calling
  assistant messages after the last user message without it get it as `""`, at the end of the message.
- **0.7.5:** reasoning replay is the host's wire (§9.5).
- **Proposal:** none for the spec yet (wire-level, provider-specific). If other entries built on Pydantic AI show
  the same backfill, a `reasoning_replay: {field: auto, backfill: empty}` option in §9.5 may be worth it.

## B8. Not proposed

- Pydantic's validation and serde error texts (gap 9): a full Pydantic port isn't the engine's job; the bindings
  write them (`check_arguments: none`).
- The REPL and the browser (Level A/B, `research/browser-use-versions/raw-output-cut.md`): the world, logged.
- `x-stainless-read-timeout` (gap 10): a header from the clock.
