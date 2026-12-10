# Trae Agent e839e559: what Fausth would need (collected, not applied)

Against Fausth **0.7.2**. The user's rule (2026-11-25): spec changes are collected per harness and decided at the
round's review. Each item: what Trae does, the stand-in in this entry, the proposal, and the earlier rows it adds to
(`docs/gaps.md`). Gap numbers refer to `NOTES.md`.

## T1. No schema check (gap 3)

Trae sends strict Responses schemas (every member required, optional ones nullable, `additionalProperties: false`)
but never checks arguments: `ToolExecutor` hands the parsed object to the tool, which reads what it needs. KIT's model
ignores `strict` and leaves optional members out, so most calls fail Fausth's check while Trae runs them.
**Stand-in:** host `reasons` returns the recorded tool text; `invalid_arguments: "{reasons}"`, `tool_error:
"{error}"`. The tokens match, but the log records `ok: false` for calls that ran. **Proposal:** with X4/CR6 ("No
schema check"): a per-harness `check_arguments: none` (the arguments reach the binding as parsed, no `invalid_arguments`
path). Adds to: X4, D1, M5, OH3, S4, CR6.

## T2. Tool-name normalisation before lookup (gap 4)

`ToolExecutor._normalize_name`: lower-case and `_` removed on both sides, so `Str_Replace_Based_Edit_Tool`, `BASH`
and the prompt's own `sequential_thinking` run the declared tools; the history keeps the model's spelling (and
`task_done` ends the run only under its exact name). **Stand-in:** `post_response` `modify` renames the calls to run
them; `wire.py` writes each call's original name from the kept Response item. **Proposal:** with the "Tool-name aliases"
rows (OpenCode O1, Hermes D3, OpenClaw, OpenHands OH4, Muse MU2): `name_match: exact | normalized` at the top level, `normalized` defined as Trae's rule,
and the rendered call keeping the model's name while the log records both.

## T3. Responses history items with provider fields (gap 5)

Trae's history is the Responses `input` list it appends to: each `function_call` item with the Response's `id`
(`fc_…`) and `status`, the reply's text as one assistant `message` item after the calls, reasoning items dropped.
**Stand-in:** the wire keeps each reply's items (`Notes`) and checks the engine's assistant message against them.
**Proposal:** with Codex X3 ("A reply as an ordered list of items") and Muse Code's rows: a Responses adapter in §9 (item shapes, provider ids carried as
`reasoning_opaque`-like call extras, text after calls), so the engine's request carries what the wire now keeps.

## T4. Argument texts the engine can't carry (gap 6)

An empty argument text is read as `{}` and sent back as `""`; a valid JSON text that isn't an object reaches the tool;
Python's `json.loads` also accepts `NaN` and `Infinity`. Fausth gives a call either `args` (an object, `raw` reading
as it) or `malformed`. **Stand-in:** the wire sends the item's own text; non-object calls are `malformed` with the
tool's recorded answer as `parse_error`. **Proposal:** with CR2 ("Unparseable argument text sent back as written"):
`as_sent` covers every text, `malformed` ones included, and a call may carry `raw` that doesn't read as an object.

## T5. Retries outside the engine (gap 9)

Trae's `retry_with` (1 + `max_retries` attempts, a random 3–30 s sleep, on any exception including a 400) wraps the
OpenAI SDK's own retries (2, for connection errors, 408, 409, 429, 5xx): up to 33 identical requests per step, none
logged. **Stand-in:** host retries; the replay follows the recorded request stream and knows the budget.
**Proposal:** with Grok G10 and CR7 ("Attempts that never reach the engine"): G10's `attempt` entry.

## Nothing new needed

- The task template with `${CWD}` (0.7.2 `user_prompt` `replace` with `${NAME}` in `with`), the nudge (0.7.0 `retry`
  with `keep_reply` and `wrap: false`), `task_done` and unparseable arguments ending the run (0.7.0 `end`), Trae's
  unknown-tool text (`texts`), `as_sent` for the argument text of earlier calls, `max_steps`.
- Not on this route, recorded for review 4: Trae's Chat Completions route writes earlier calls as Python's default
  `json.dumps` (OH2's `python_dumps` row, overnight item 37).
