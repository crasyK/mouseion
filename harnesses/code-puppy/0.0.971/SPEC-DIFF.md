# Code Puppy 0.0.971: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-8 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is
decided.

Code Puppy fits 0.7.2 well: `pre_check` `modify` with `shown: modified` and `args_text` carries its argument text,
`post_response` `retry` (`wrap: false`) and `end` its reply handling and retry budgets, `replace_context` with
`messages` and the `pre_request` input its compaction, `user_prompt` `replace` its task rewrite, host values its
prompts. What stays host code is below.

## PU1. Argument text = the validated arguments (gap 1; review 8, beside OpenHands OH2 and Crush)

- **Code Puppy:** pydantic-ai writes every earlier call as `pydantic_core.to_json(call.args)`, and Code Puppy's tool
  patch has replaced `call.args` by `json.dumps(validated_args)` for a call that ran. So a call that ran goes back as
  its **validated** arguments: top-level members in the schema's order, defaults filled, lax coercions applied
  (`"30"` → `30`, `1.0` → `1`, `"false"` → `false`), emoji stripped from shell commands and file writes, compact,
  non-ASCII as is, pydantic_core's number forms (`0.00001`, `1e-6`, `1e+16`). A call that failed validation goes back
  as parsed (the model's member order, duplicates collapsed, pydantic_core's number forms); text that isn't a JSON
  object as `{"INVALID_JSON":"<text>"}`.
- **Fausth 0.7.2:** none of `model_order`, `sorted_ascii`, `as_sent` (§9.4). The rebuild's `cp_args` hook gives the
  text for every call of a declared tool (`pre_check` `modify`, `shown: modified`, `args_text`); the host computes it
  (tools.py, checked against Code Puppy's own functions on 82 calls). An unknown tool's call gets no `pre_check`, so
  its `model_order` text stands, and the wire writes pydantic_core's number forms where they differ (a stand-in).
- **Proposal (pick one; the review compares with OpenHands's `python_dumps` and Crush's repaired `json.dumps`):**
  (a) a fourth closed form `validated`: the arguments as the schema check leaves them, members in the schema's
  `properties` order, absent optional members with a `default` filled with it, then written compactly as
  `model_order` writes values. It needs a coercion step Fausth doesn't have (§3.2 validates, never coerces), so it
  only fits if a lax check arrives with it; (b) keep it host-side: `args_text` from a `pre_check` hook, as now, and
  add only a `{"INVALID_JSON": text}`-style form for unparseable text (`malformed_text: wrap_object`, next to CR2's
  `as_sent` and fx/Vibe's `{}`). Recommendation: (b): one harness family (pydantic-ai) needs (a), and its coercion
  rules are pydantic's.

## PU2. The no-output feedback as a system message (gap 4)

- **Code Puppy (pydantic-ai):** a reply with neither text nor calls is not answered; the model is asked again with
  `Please return text or call a tool.` as a `{"role":"system"}` message after the request's messages, and it stays in
  the history (later requests carry it where it was; the back-fill rule doesn't count it as a user message).
- **Fausth 0.7.2:** a `retry`'s `text` is a user-role message (§5.4); system and developer messages exist only as
  context messages before the conversation (§9.3). The rebuild retries with `wrap: false`, and the wire sends a user
  message of exactly that text after the task as role `system`.
- **Proposal:** `role: system | developer | user` (default `user`) on a `retry`'s text and on `wrap: false`
  `add_context`/`continue`: a message of its own with that role in the conversation, rendered by the Chat
  Completions adapter as a message of that role (OpenAI-compatible servers take mid-conversation system messages;
  omp's `<system-injection>` and Claude Code's system reminders are the user-role cousins).

## PU3. The reply's text cleaned before it enters the history (gap 5)

- **Code Puppy:** emoji_filter's `stream_event` callback strips emoji (and ZWJ, VS-16) from the streamed text parts,
  but it is scheduled with `asyncio.create_task`, and only a PartStartEvent's TextPart is the object pydantic-ai keeps
  (a later delta is buffered as a string before its event is yielded). So the history, and every later request,
  carries the text with emoji stripped from the first `content` chunk of each text part only; emoji in later chunks
  stay. pydantic-ai also joins a reply's text parts (split by reasoning or a tool call) with `\n\n`. The reasoning
  is untouched.
- **Fausth 0.7.2:** `post_response` `modify` changes calls only (§5.4); the `assistant` entry keeps the reply's text.
  The rebuild's wire sends the text as pydantic-ai keeps it, from the stream's parts recorded by the host (a
  stand-in, counted in the report when it differs from the model's text).
- **Proposal:** `text` on `post_response` `modify` (optional): the reply's text as later requests show it; the
  `assistant` entry keeps what the model sent, the `hook` entry logs the new text (as `args_text` is logged).

## PU4. Reasoning back-filled empty on the current turn (gap 9)

- **Code Puppy (pydantic-ai `'auto'`):** reasoning goes back under the field it arrived in; when exactly one field name
  occurs among the assistant messages, every tool-calling assistant message after the last user message that lacks it
  gets it as `""`, appended after `tool_calls`; a newer user message (a compaction summary) ends that for the turns
  before it.
- **Fausth 0.7.2:** the Chat Completions adapter sends logged reasoning as `reasoning_content` per `reasoning_replay`
  (§9) and never writes an empty one. The rebuild's wire does the back-fill and keeps each reply's field name.
- **Proposal:** with Kimi's `reasoning_key` row: an adapter setting `reasoning_backfill: none | turn` (`turn`: an
  empty reasoning field on tool-calling assistant messages after the last user message, written after the calls).

## PU5. An unknown tool's name repr-quoted inside a JSON string (gap 13)

- **Code Puppy (pydantic-ai):** `{"error":"Unknown tool name: 'bash'. Available tools: 'activate_skill', …"}`: the
  name as Python's `repr` writes it, inside a JSON string.
- **Fausth 0.7.2:** `{tool}` is inserted as it is (§8.2). The file's template is right for plain names; a name with a
  quote or backslash would differ (not seen; the host would stand in).
- **Proposal:** Vibe V1's `{name:json}`, plus `{name:pyrepr}` only if a second harness needs it (custom so far).

## PU6. A sub-agent chosen by the model by name, with a resumable session (gap 7)

- **Code Puppy:** `invoke_agent(agent_name, prompt, session_id?, background?)` runs one of eight agents (each its own
  prompt and tools, `agents/*.yaml`) in-process; a `session_id` the model got from an earlier result continues that
  sub-agent's history; `background: true` returns at once.
- **Fausth 0.7.2:** §13.1 launches the harness a tool's arguments or a handler's `with` hands over; picking one of
  several included harnesses by an argument value, and resuming an earlier launched run, are host conventions. The
  rebuild's binding maps `agent_name` to `agents/<name>.yaml`; continued sessions and background runs are not built.
- **Proposal:** a deployment note in §13.1 (a tool's binding may choose among harnesses the file includes by an
  argument value) and a resumable launched run (`resume: <key>`: the launched run's log continues with a new user
  message). Background runs: AG2's `detach: true` (the "children alongside the parent" row).
