# DB-GPT 0.8.3: context management

`AgentContext(enable_context_management=True)` gives the agent a `ContextManager` (`dbgpt/agent/core/context/`):
`ContextBudgetConfig()` with `max_context_tokens` 120,000 less 4,096 reserved (effective budget 115,904), thresholds
warning 0.70, error 0.90, critical 0.95. Each round `manage_context` counts the messages (system, history, memory;
not the final user prompt) with `ProxyTokenizerWrapper` (tiktoken; GLM falls back to `cl100k_base`) and:

- normal (< 70 %): unchanged;
- warning: layer 1 truncates old observations (to 500 characters after 5 rounds), layer 2 drops old rounds;
- error: layer 3 asks the model for a summary (`generate_text`, a separate request);
- an LLM error that says the context is too long: layer 4, reactive compaction, and the round is asked again.

Separately, a tool result over 100,000 characters is persisted to disk and shown as a preview (`ToolResultStorage`).

BIRD's databases keep the context far below the warning threshold: the system prompt is about 22 KB plus the schema,
at most five fragments, `sql_query` output capped at 20,000 characters. The copy rebuilds only the normal state: it
checks that the context's UTF-8 bytes stay below 70 % of the budget (cl100k_base never has more tokens than bytes);
above that it reads the launcher's log of `ContextBudgetTracker.get_state` (tokens and state) and requires "normal",
else the replay ends as not rebuilt.
