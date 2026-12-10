# Memory

None across runs: the graph's state lives in the `MemorySaver` of one `ainvoke` (in memory, one thread id per run)
and is gone afterwards. No files, no vector store, no user profile.

Within a run, the supervisor's **notes** (every tool message's content) are the memory that reaches the report, and
`raw_notes` (each researcher's tool and AI messages joined) are kept in the state but never sent to a model.
