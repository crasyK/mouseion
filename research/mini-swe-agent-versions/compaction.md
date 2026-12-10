# mini-swe-agent 2.4.6: compaction

**None.** mini-swe-agent keeps every message and sends the whole list every time; there is no summary, no pruning,
no truncation of old tool results, and no context-window setting. The only size control is the per-result cut
(10,000 characters, `tool-results.md`).

When the context outgrows the window, the provider refuses the request; LiteLLM maps that to
`ContextWindowExceededError`, which mini doesn't retry (`abort_exceptions`), and the run ends with that exception
(`request-assembly.md` §5). On the leaderboard this ended 212 trials on the 262k-token models, a median 99.8% full
(`board-trajectories/wire/README.md`, point 4). On KIT's GLM-5.3-Flash (a 1M-token window per Hermes's catalog) a
Terminal-Bench run is unlikely to get there.

For Fausth: nothing to express; the rebuild declares no `pre_request` hook.
