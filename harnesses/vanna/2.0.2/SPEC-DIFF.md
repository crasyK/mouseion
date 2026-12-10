# Vanna 2.0.2: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Item numbers are `NOTES.md`'s gap table. Nothing here is decided.

## The question of this entry: a data agent on a text-to-SQL library

**Every request Vanna sends fits 0.7.5 and the bytes match** (12 recordings, 92 of 92 requests byte-identical). Vanna
is a plain tool loop; what sets it apart is around the tools: a library's argument check, a stream reader that
repairs what it can, and a server that answers many questions with one agent whose memory and files outlive each
conversation. The harness file is one page; the bindings (385 lines) port pydantic, pandas and DemoAgentMemory.

## V1. The tool library checks arguments (pydantic), with its own text

- **Vanna:** `ToolRegistry.execute` runs `model_validate(arguments)` (lax mode: numeric strings to numbers, integral
  floats to ints, extras ignored) and returns `Invalid arguments: <str(ValidationError)>` (pydantic's multi-line text
  with `input_value` cut at 50 bytes and an errors.pydantic.dev link).
- **0.7.5:** `check_arguments` checks against the JSON Schema with Fausth's texts; `none` leaves it to the binding.
- **Here:** `check_arguments: none`; the binding ports pydantic's coercions and text (checked on 2,000 argument objects).
- **Proposal: none.** A library's checker is the library's (Codex's and Hermes's own checks went the same way).

## V2. The adapter repairs arguments and drops nameless calls

- **Vanna:** argument text that isn't JSON becomes `{"_raw": text}`, a non-object JSON value `{"args": value}`, empty
  text `{}`; a streamed call without a name is dropped, a missing id becomes `"tool_call"`. The repaired dict is what
  goes back (`json.dumps`).
- **0.7.5:** `argument_text: python_dumps` covers the re-dump; the repair happens before Fausth sees the call.
- **Here:** the wire gives the engine the repaired call (its raw text is the re-dumped dict).
- **Proposal: none.** Adapter behaviour, like every entry's stream reader.

## V3. SDK retries, then the question ends

- **Vanna:** the OpenAI SDK sends again up to twice on no answer, 408, 409, 429, ≥ 500, never once a stream has
  begun; anything else that fails reaches `Agent.send_message`, which shows an error card and ends the question.
- **Here:** the host (`run.py` Session emulates the SDK; other failures end the run with HostEnd).
- **Proposal: none** (host-side, as every SDK entry).

## V4. One agent answers several questions, each a fresh conversation, sharing tool state

- **Vanna:** the server's agent outlives conversations: each question builds a new system prompt (with the date) and
  a new conversation, while DemoAgentMemory and the user's CSV files persist in the process.
- **0.7.5:** a run is one conversation; the host may keep state between runs.
- **Here:** one Fausth run per question; the host's `Tools` (files, memory) are shared across a task's runs; the
  world log's question entries give each run's date.
- **Proposal: open question, not a proposal.** Several entries now run "sessions" of conversations against shared
  tool state (Nod's turns, pine's events); whether Fausth names a session of runs is for the
  cross-harness review. Nothing in Vanna needs more than the host.
- **In 0.7.7** (the user's decision 41): a session of runs (spec §13.3). The runner hands each question's run its
  session, `{id: <recording name>, position: <question number>}`, which `run_start` logs (layer 1, linked logs); the
  tools' state stays the host's, as the spec now says.

## V5–V7 (fit 0.7.5 or are the world)

- **V5** Plotly's chart: the model sees only "Created visualization …" or the exception's text; whether Plotly raised
  is taken from the world log (decision 32's cut). None.
- **V6** `reasoning_replay: none`: Vanna reads only content and tool calls from the stream; OpenRouter's
  `reasoning_details` (streamed in every reply) never go back. Fits.
- **V7** `max_tool_iterations` 10 is `max_steps: 10` exactly (two recordings end there); `${DATE}` per run is the
  standard host value. Fits.
