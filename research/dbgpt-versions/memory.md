# DB-GPT 0.8.3: memory, the history the model sees

DB-GPT's agent never sends its conversation as such: each request is rendered from memory.

## Writing (`Role.write_memories`, after each round)

A `StructuredAgentMemoryFragment` of `{thought, action, observation, [action_input], [phase], [action_intention],
[question]}`:

- `thought`: the output's thoughts, else the reply's text;
- `action`, `action_input`: the output's (absent for a failed reply);
- `observation`: the check's failure reason, else the output's observations (the raw tool result);
- `question`: only on round 0 (`current_retry_counter == 0`).

When the check passed and there is an action, `_write_op_snapshot` writes
`$DBGPT_HOME or ~/.dbgpt/workspace/op_snapshots/<conv_uid>/step_<round+1:03d>_<action with non-[alnum-_] as _>.json`
and the fragment keeps that path (`/home/runner/.dbgpt/…` in the image). Rounds that failed write no snapshot, so step
numbers skip them.

`ShortTermMemory(buffer_size=5)`: a new fragment is appended and the oldest dropped beyond five. The question survives
only in the first fragment, so after five rounds the history no longer starts with it; the user prompt at the end
always repeats it.

## Reading (`ReActAgent.read_memories`)

Per fragment: a user message `Question: <question>` (if any), an assistant message joining `Thought: …`, `Phase: …`,
`Action: …`, `Action Input: …` with newlines (possibly empty), and, when the observation is not empty, a user message
`Observation: <observation>` plus `\n[Full detail available at: <snapshot path>]` when there is a snapshot and the
observation isn't a `<persisted-output>` preview.

The copy (`tools.Memory`) keeps the same fragments and renders the same messages; the `pre_request` hook replaces the
context with them before every request.
