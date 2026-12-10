# ChatDev 2.2.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Item numbers are `NOTES.md`'s gap table. Nothing here is decided.

## The question of this entry: a multi-agent role system

**Every request ChatDev sends fits 0.7.5 and the bytes match** (static check and recordings: the run's README). What
sets ChatDev apart is above the agents: a workflow graph decides which role speaks next, with what messages, and how
often. Each agent's own turn is a plain tool loop that a Fausth file holds exactly; the graph (cycles, keyword edges,
loop counters, persistent input queues) lives in the host.

## 1. A workflow graph of agent nodes

- **ChatDev:** `ChatDev_v1.yaml` is 26 nodes and their edges. The scheduler finds cycles (Tarjan), layers the rest,
  iterates each cycle until nothing inside is triggered or something outside is, and runs a layer's items in threads.
  Edges carry an agent's output to the next one as a `user` message when its text matches a keyword condition
  (`<INFO> Finished`), clear queues, and trigger. Literal nodes inject fixed phase prompts; loop counters end a cycle
  after N rounds; agents with `context_window: -1` keep every message they ever received, plus their own outputs and
  the assistant messages of their earlier tool loops.
- **0.7.5:** a file is one agent; `core_spawn` and §13.1's launched runs make a tree of runs started by a model's call
  or a hook. Nothing describes peers that hand messages to each other in a graph.
- **Here:** the host runs the graph (`graph.py`, 660 lines, ChatDev's scheduler ported) and starts a Fausth run for each
  agent execution.
- **Proposal: open question.** Whether Fausth should describe a multi-agent topology (a "system" file naming agent
  files and edges with conditions) or leave orchestration to the host. Two entries now put a graph in the host (Open
  Deep Research's LangGraph routing, ChatDev's workflow); ChatDev's is the richer case (cycles, counters, persistent
  queues). No proposal yet.

## 2. An agent run that starts from messages the host hands over

- **ChatDev:** an agent's request is its role, then its input queue (task, phase prompts, other agents' outputs, its
  own history); the last message is a `user` message.
- **0.7.5:** §13.1 (0.7.4) lets a launched run start from history; the engine asks the host's `history()` at any run's
  start, so a top-level run can too.
- **Here:** each execution is a top-level run whose `history()` is the queue but its last message, and whose task is
  that last message. A queue that ends with an assistant message isn't covered (it doesn't happen in ChatDev_v1).
- **Proposal: none.** A note in §13 that a host may give a top-level run history would make it explicit.

## 3. File tools on a workspace

- **ChatDev:** save_file, read_file_segment, apply_text_edits, list_directory … act on the run's workspace.
- **Here:** their results come from the world log; the uv tools are ported over the raw subprocess outcomes, with
  where a symbolic link in the workspace leads (`.venv/bin/python`) taken from the log too.
- **Proposal: none** (decision 32: the world is cut where the original's code ends).

## 4. A fixed temperature

- **ChatDev:** `temperature: 0.7` in every request (the provider's default; a node's params could change it).
- **Here:** the wire. **Proposal:** `request.temperature`, as GPT-Researcher G1 and STORM T3 propose.

## 5. A malformed argument text runs as `{}`

- **ChatDev:** `_parse_tool_call_arguments`: an empty text, a text that isn't JSON or isn't an object → `{}`; the
  function runs (and usually raises a missing-argument `TypeError`). The model's text goes back unchanged (the output
  item).
- **0.7.5:** a response call either has arguments its `raw` text reads as, or is malformed (`parse_error`) and refused
  with `malformed_arguments`.
- **Here:** the wire gives the engine the call with `{}` and no raw text, so it runs; the request shows the model's
  text from the answer's item. **Proposal: none** (adapter; Vanna V2's precedent).

## 6. Reasoning items sent back within a tool loop

- **ChatDev:** the Responses output items (reasoning with its `content`, message, function calls, ids and statuses)
  go back verbatim while the loop lasts; a later execution of the node starts from plain messages.
- **0.7.5:** `reasoning` rides in the neutral request; `reasoning_replay: turn` sends it back within the current tool
  loop. **Here:** the wire keeps each answer's items. **Proposal: none** (fits `turn`; the item form is the adapter's).

## 7. Threads whose order is a race

- **ChatDev:** a layer's items start together; their order (and the order of the messages they hand a common
  successor) depends on the hash seed and timing. **Here:** the host follows the world log's node starts; the order
  of the messages in a queue isn't in the log (in `guess` and `primes` the task and the coding prompt reached
  Programmer Coding the other way round with the same node lines), so the replay takes the order whose request the
  recording has. **Proposal: none** (world; a later launcher could log each delivery).

## 8. Retries and fallbacks

- **ChatDev:** the SDK retries twice; any exception from the Responses call sends the request again as Chat
  Completions (`call_model`); tenacity retries the node's call up to five times; a call that still fails becomes the
  node's output text (`Error calling model …`) and the graph goes on. **Here:** the SDK's resend after the 300 s
  client time-out is replayed (two recordings: an answer of 282 s and one of 358 s upstream); the rest isn't covered.
  **Proposal: none** until seen.
