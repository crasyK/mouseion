# Compaction (9ef5fd0)

None. The conversation only grows. Its limits are the turn limit (max_tool_calls + 1), the output-token budget
(262,144 in all) and the model's context: a 400 with a context-length message ends the rollout (`prompt_too_long`).
