# SWE-agent: compaction

**None in Harbor's configuration.** default.yaml's only history processor is `cache_control` (marks, not removal;
`request-assembly.md` §3). Every request carries the whole history: system, instance message, every accepted turn and
result. Failed replies and their error messages are never kept (`request-assembly.md` §4), and observations over
100,000 characters are cut when they enter the history (`tool-results.md` §2), which bounds each turn but not the
total.

SWE-agent has other processors (`last_n_observations`, `closed_window`, `remove_regex`, `tag_tool_call_observations`,
`image_parsing`) used by older or other configs; none is active here.

The window: `max_input_tokens` is taken from LiteLLM's cost map (`None` for this model: a warning on every request, no
check) unless set (`--ak max_input_tokens=`). When the provider rejects a too-long request with a message LiteLLM maps
to `ContextWindowExceededError`, the run ends (`exit_context`) with an autosubmission (checked: one request, then the
end); another 400 wording is retried up to 20 times first.
