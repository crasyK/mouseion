# OpenHands SDK 1.64.1: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-4 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (round 4). Gap numbers are `NOTES.md`'s.

Nothing here is decided. OpenHands's needs are about **the argument text and the call's outcome**: which text,
which name, which result each call gets is decided by the SDK's own pipeline, and the request is rendered from its
event log in an order of its own.

## OH1. The prompt and a context message as parts of one system message (gap 1)

- **OpenHands:** one `system` message whose content is two text parts: the static prompt (shared across conversations,
  for caching) and the dynamic part (`<CURRENT_DATETIME>`, skills); `{"content":[{"type":"text","text":<static>},
  {"type":"text","text":<dynamic>}],"role":"system"}`.
- **Fausth 0.7.2:** a `session_start` `add_context` without `message` is appended to the prompt with the wrapper
  (§9.1); with `message: {role: system}` it is a message of its own after the prompt (§9.3).
- **Stand-in:** `message: {role: system, group: dynamic}`; the wire writes the prompt and the leading `system` context
  messages as the parts of one message.
- **Proposal:** a reserved group name that joins the prompt's message: `message: {role: system, group: "@prompt"}`
  makes the text a further part of the system prompt's own message (the neutral request's `system` becomes `system`
  plus `system_parts: [<prompt>, <text>…]`, `system` staying the parts joined with `"\n\n"` for adapters that send one
  text). A caching split of the system prompt (pi? Claude Code's `cache_control` blocks) would use the same.

## OH2. Argument text: Python's default `json.dumps`, and the model's text for failed calls (gap 2)

- **OpenHands:** a call that passes is sent back as `json.dumps(arguments)` with Python's defaults: `", "` and
  `": "` separators, every non-ASCII character as `\uXXXX` (surrogate pairs above U+FFFF), `/` unescaped, members in
  the model's order (a name given twice: the first position, the last value), integers exact, floats as `repr`, taken
  *after* the SDK's repairs (aliases, an inferred `command` inserted first, JSON strings decoded into lists, chunked
  strings joined, `null` members dropped, a typo'd `security_risk` moved last). A call that fails keeps the model's
  text byte for byte; text that isn't strict JSON is replaced by `{"_openhands_malformed_tool_call": true, "error":
  "<the error text>"}` (written by the same `json.dumps`). Traced end to end: `Agent._get_action_event`
  (`normalized_tool_call.arguments = json.dumps(arguments)`), `_emit_tool_error` (the original `tool_call`, or the
  marker), `ActionEvent.to_llm_message` → `MessageToolCall.to_chat_dict` (the string as stored) →
  `Message.to_chat_dict` → LiteLLM 1.108.18 (passes `arguments` through) → the OpenAI SDK (`json.dumps(body,
  ensure_ascii=False)`, compact: the outer body escapes the inner text's quotes, nothing else). Observed in the static
  check: `{"security_risk":"LOW","command":"echo  ü ü","summary":"Echo"}` went back as
  `{"security_risk": "LOW", "command": "echo  ü ü", "summary": "Echo"}`.
- **Fausth 0.7.2:** three forms (§9.4): `model_order` (compact, ECMAScript), `sorted_ascii` (compact, sorted, ASCII),
  `as_sent`; a `pre_check` `modify` with `shown: modified` and `args_text` gives one call another text.
- **Stand-in:** `argument_text: as_sent` (failed calls keep the model's text); the `pre_check` hook gives every valid
  call `args_text` = the SDK's `json.dumps` text. When pydantic's lax mode accepted a value the schema rejects (`"5"`
  for a number), `args` and the shown text can't agree (§5.4 requires `args_text` to read as `args`): the call runs
  with conforming arguments and the wire sends the SDK's text (CL3's row).
- **Proposal:** a fourth closed form **`python_dumps`**: read `text` as Python's `json.loads` reads it (§9.4's
  `sorted_ascii` rules for numbers and duplicate names), then write it as `json.dumps` with default arguments: members
  in their order (a duplicate name at its first position with its last value), `", "` between members and items,
  `": "` after names, strings as `sorted_ascii` writes them (ASCII escapes, surrogate pairs), integers exact, doubles as
  `float.__repr__`; indented (`{args_indented}`): `json.dumps(…, indent=2)`. With it, the repair hook needs no
  `args_text` (`shown: modified` writes the repaired arguments in the form). For OpenHands's failed calls, a
  `shown: raw` on `pre_check` `modify` (the model's text byte for byte, in any form) would replace `as_sent`.
  Recurs (overnight item 37): Crush after its repair, Trae on Chat Completions; Code Puppy's validated arguments in
  schema order is a fifth shape.

## OH3. Validation that is not the JSON schema (gap 3)

- **OpenHands:** the action models validate (pydantic 2.14, lax: `"false"` is false, `"5"` is 5.0; `extra="forbid"`
  after `security_risk` and `summary` are removed; defaults filled); the error text is `Error validating tool '<name>':
  <pydantic's message>. Parameters provided: [<keys>]`, with pydantic's version in its URLs. The schema the model sees
  says less (task_tracker requires nothing; no `additionalProperties: false`) and more (an enum for `security_risk`,
  which the SDK pops unchecked when no analyzer is set).
- **Fausth 0.7.2:** the engine checks the declared schema; `reasons` from the host replace §8.1's words, but only
  when the schema check fails.
- **Stand-in:** `pre_check` `modify` with `args: []` (`shown: model`) for every call the SDK rejects, so the engine's
  check fails and `invalid_arguments: "{reasons}"` gives the host's text; `modify` to conforming arguments for every
  call the SDK accepts.
- **Proposal:** a `pre_check` decision **`reject`** with `text` (the call fails with this text as its error, no schema
  check, `shown` as for `modify`), with X4's `check_arguments: none` for harnesses whose validator never agrees with a
  JSON schema. Recurs: Cline (lenient schemas, its own words), fx (no schema), Codex X4, Hermes D1, mini M5.

## OH4. Aliases whose failed calls show the model's name (gap 4)

- **OpenHands:** `bash`, `command`, `execute`, `execute_bash`, `git`, `reset` → `terminal` (the last two prefixed to
  the command), `str_replace`, `str_replace_editor` → `file_editor` (with `command` inferred), an XML tail cut from the
  name, an unknown `grep` → a `grep`/`rg`/`python` command depending on the container, bare `find`/`git`/`ls`/`pwd` →
  that command. A call that passes is shown under the new name; one that fails is shown under the model's name, and
  its tool message names the requested tool (`Cannot infer …`: the alias target).
- **Fausth 0.7.2:** `post_response` `modify` renames for running and for showing at once.
- **Stand-in:** `modify` renames; the wire sends the requested name for failed calls (and the validation text for an
  undeclared name whose text isn't JSON, which Fausth answers with the unknown-tool text).
- **Proposal:** a member `shown: model` on a `post_response` `modify` call item (run under `tool`, keep showing the
  model's name), and the per-tool `aliases` of the round-1 row "Tool-name aliases" (OpenCode O1, Hermes D3, OpenClaw;
  now four harnesses).

## OH5. The request rendered in the harness's event order (gap 5)

- **OpenHands:** the request is `events_to_messages` over the event log. Per reply: each call's action event as it is
  read, a failed call's error event right after it, then the results of the calls that ran. Consecutive action events
  of one response form one assistant message, so a failed call between two valid ones splits the reply into two
  assistant messages (the second without content) and its error comes before the first call's result. Consecutive
  plain user messages are merged into one message of several parts.
- **Fausth 0.7.2:** one assistant message per reply, its tool messages in call order (§9.3); a message of its own is
  never merged.
- **Stand-in:** the wire rebuilds the SDK's order from the host's per-call outcome.
- **Proposal:** none yet beyond the existing "Results in an order other than the calls'" (Gemini CLI GC1, Grok G3):
  G3's log-order rendering would cover the result order; the split assistant message is OpenHands's alone (custom).
  The merging of user messages into parts joins Qwen Q2 and Cline CL4 ("A user message of several text parts").

## OH6. The stuck detector (gap 6)

- **OpenHands:** before each step, after three responses in a row that repeat one failing call, a nudge (a user
  message); then STUCK, which ends the run before the request: one action-error streak over three, four identical
  action/observation pairs, three empty replies in a row, an alternating pair six times.
- **Fausth 0.7.2:** `pre_request` can add context, not end the run.
- **Stand-in:** the `pre_request` hook adds the nudge (`wrap: false`); the host ends the run (`host_end`) on STUCK.
- **Proposal:** F5's `end` on `pre_request` (fx F5, Cline CL2, mini M2, Hermes D3; now five harnesses).

## Custom (host, no spec concept)

- the body (`max_completion_tokens: 16384`, `prompt_cache_key` = a per-run uuid4, also the `x-litellm-session-id`
  header), content as part lists with blank parts dropped, `content: ""` for an empty message, no reasoning sent back;
- the SDK's error results as two text parts; tool texts middle-cut at 50,000 characters when serialised;
- provider call ids kept even when duplicate or empty;
- LiteLLM's reply reading (`<think>` split), identical re-sends (5 retries, 8–64 s), the run ending on an HTTP error
  it doesn't retry or a context-window error (no condenser under Harbor's runner).
