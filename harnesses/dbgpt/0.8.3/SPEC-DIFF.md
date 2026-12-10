# DB-GPT 0.8.3: what Fausth would need (collected, not applied)

Against Fausth **0.7.6** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Item numbers are `NOTES.md`'s gap table. Nothing here is decided.

## The question of this entry: an agent without a conversation

**Every request DB-GPT sends fits 0.7.6 and the bytes match** (12 recordings, 44 of 44 chat requests and 54 of 54
embedding requests byte-identical). DB-GPT's ReAct agent keeps no message list: each request is rendered from the
system prompt, the dialogue's earlier turns, the last five memory fragments and the question. The model calls tools
natively, but the next request shows each round only as a "Thought / Action / Action Input" text and an
"Observation" message. So the engine's own conversation is never sent; the harness file is a prompt, the tools and
two hooks, and the bindings (about 590 lines) port the ToolPack, the memory and the text ReAct parser.

## D1. Every request rendered afresh from the agent's memory

- **DB-GPT:** `_load_thinking_messages` builds system, history (user/assistant pairs), the fragments' messages
  (`read_memories`: question on round 0, the assistant's step text, the observation with
  `[Full detail available at: <snapshot path>]` when a snapshot was written), and `Question: …`, every round.
- **0.7.6:** a `pre_request` hook may answer `replace_context` with `messages` (0.7.2), and the chain continues after
  it (0.7.5).
- **Here:** the handler `dg_step` answers `replace_context` with all messages before every request; the texts are in
  `with`.
- **Proposal: none.** It fits. Worth a line in the spec's examples: an agent whose memory, not its conversation, is
  the context is written this way (AIDE and AgentLab are the same shape).

## D2. The host runs the calls after the reply

- **DB-GPT:** `act` runs the reply's calls through the ToolPack (unknown tool → `No tool found for execution`;
  undeclared arguments dropped; a JSON result with `success: false` or `error_code` is a failure; several calls
  joined by `"\n\n"` with a JSON list of observations); `verify` checks the round; the memory fragment is written;
  the agent loops until terminate or `max_retry_count` 60.
- **0.7.6:** the engine runs declared calls itself and appends tool results to its conversation; here that
  conversation would be thrown away each round.
- **Here:** `post_response` handler `dg_reply` runs the calls host-side and answers `retry` (nothing added; the next
  `pre_request` renders the new state) or `end`. The engine's log shows no tool calls.
- **Proposal (open):** AgentLab A1's `post_response` decision `call: {tool, input}`, logged as a call, its result not
  rendered: it would make DB-GPT's calls visible in Fausth's log. Not needed for the bytes.
- **In 0.7.7** (the user's decision 41): `dg_reply` reads the calls the ToolPack would run and answers `retry` with
  them as `call`; the engine runs each through its tool's binding (the ToolPack's `run_tool` over the world) and logs
  it as a call with its `tool_result`, not rendered. The next `pre_request` (`dg_step`) finishes the round from those
  outputs (the joined action output, `verify`, the memory fragment) and answers `end` when the agent is done, so the
  run now ends at a `pre_request` hook instead of the `post_response` one. A name the ToolPack doesn't know never
  runs: its failure is the handler's, as DB-GPT's is the ToolPack's.

## D3. A memory of five fragments with a snapshot path per step

- **DB-GPT:** `ShortTermMemory(buffer_size=5)`; each fragment's observation gets the path
  `…/op_snapshots/<conv_uid>/step_<round+1>_<action>.json` when the check passed and there was an action.
- **Here:** host memory; the window and the texts in `with`.
- **Proposal: none** (host state).

## D4. A text ReAct fallback

- **DB-GPT:** a reply without native calls is parsed (`parse_current_step`: `Thought:`, `Action:`, `Action Input:`;
  JSON input as a dict); the action runs as a tool; for terminate, `Terminate.run` on the whole text overrides the
  output. GLM fell back to text in 11 of 44 replies, imitating the memory's text form, once inventing the action
  `sql_query (3 parallel calls)` (answered `No tool found`).
- **Here:** the `post_response` handler parses and runs it (ported; the port check compares it on 24 texts).
- **Proposal:** as D2 (a call from text, mini-swe-agent's and AgentLab's rows).
- **In 0.7.7:** as D2: the parsed step is the decision's `call` (terminate's override stays the handler's: it runs no
  tool).

## D5. Context management by token share (not exercised)

- **DB-GPT:** `ContextManager` with a 115,904-token budget: at 70 % truncate old observations and drop old rounds, at
  90 % ask the model for a summary (a separate request), on a context-too-long error compact and ask again; results
  over 100,000 characters persisted to disk with a preview.
- **0.7.6:** `when: {tokens}` on a `pre_request` hook plus `replace_context` and a side request cover layers 1–3 in
  form.
- **Here:** not rebuilt; the replay checks the normal state (bytes below 70 % of the budget, else the launcher's log
  of `ContextBudgetTracker.get_state`). The largest request was 17,663 prompt tokens.
- **Proposal: none yet** (unrecorded).

## D6. A null stream resent; SDK retries

- **DB-GPT:** a stream with no text and no calls is sent again, three tries; the OpenAI SDK resends twice on no
  answer, 408, 409, 429, ≥ 500.
- **Here:** host (the wire and `Session`). Not reached.
- **Proposal: none.**

## D7. Embedding requests outside the loop

- **DB-GPT:** at start-up and at each datasource's registration, the schema is read twice and embedded in groups of
  ten (field chunks first when a table's columns pass 512 characters), databases in parallel.
- **Here:** host side requests, rebuilt from the world's `db` reads and matched by content.
- **Proposal: none** (side calls; Hermes's and Open Deep Research's rows).

## D8. The database block rendered by jinja2

- **DB-GPT:** the system prompt's datasource section (tables, columns, indexes) from the connector.
- **Here:** `${DATABASE}` host value, built by the binding from the world's reads.
- **Proposal: none.**

## D9. Earlier turns before the memory

- **DB-GPT:** a second question in the same conversation sees the first as `Question: …` / final answer pairs, then a
  fresh memory.
- **Here:** one Fausth run per question; the host's dialogue goes into `replace_context`.
- **Proposal:** Vanna V4's open question, a "session" of runs.
- **In 0.7.7** (the user's decision 41): a session of runs (§13.3). The second question's run gets the session
  (`id`: DB-GPT's conv_uid, `position`, `runs`: each earlier question with DB-GPT's final answer); the file's
  `session: {history: {}}` makes them the run's `history` entry, and `dg_step`'s `replace_context` keeps them by index
  (`{keep: i}`) before the fresh memory. The pairs are messages in DB-GPT too, so no host value was needed.

## D10. Wall-clock limit, sub-agents, report agent (not exercised)

- **DB-GPT:** `max_timeout` 900 s per question; `dispatch_parallel_tasks` (up to three sub-agents) and
  `generate_report` (a report agent) among the tools.
- **Here:** not rebuilt; no BIRD question reached them.
- **Proposal: none yet.**
