# STORM 1.1.1: memory

None between runs, except the caches (`side-calls.md`): LiteLLM's disk cache in `~/.storm_local_cache` answers a
request seen in an earlier run with the same HOME. Within a run, the information table built from the conversations
feeds the sections.
