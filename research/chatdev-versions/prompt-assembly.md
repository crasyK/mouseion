# Prompt assembly

## System prompt

`AgentNodeExecutor._build_system_prompt`: the node's `role`, and nothing else (no skills in ChatDev_v1; no date, no
workspace, no tool list). The roles are the workflow file's, with its `vars` filled in by `utils/vars_resolver.py`
(`${COMMON_PROMPT}` in each: "ChatDev is a software company powered by multiple intelligent agents, … the mission of
\\"changing the digital world through programming\\"." — the backslashes are in the file and reach the model).
`system-prompts-2.2.0.txt` has the nine. Five agents share the Programmer role text (Coding, Code Complete, Code
Review, Test Error Summary, Test Modification), with phase-specific endings.

## The rest of the conversation

An agent sends (input mode `messages`, the default) the system prompt and then its whole input queue, in arrival
order: the task (from USER, a `user` message), the phase prompts of the literal nodes (each a `user` message; their
texts are in the workflow file), the outputs of the agents before it (`user` messages: carried data takes the role
`user`), and, for the agents that keep context (`context_window: -1`), their own earlier outputs as `assistant`
messages and the assistant messages of their earlier tool loops (restored from the `context_trace`, text only).
No message is cut, summarised or wrapped.

## The model's name

Every agent node says `name: gpt-4o`. The recording run's launcher writes the run's model there (all nine) into a
copy of the file before ChatDev reads it; nothing else in the file changes.
