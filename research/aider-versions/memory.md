# Aider 0.86.2: memory

**None that reaches the model across trials.** Aider has no memory tool and no notes file; within a run the history
(`done_messages`) is its only memory, rebuilt into each request (`prompt-assembly.md`).

What Aider writes, and whether any of it could carry between trials:

| Path | What | Model-facing? |
|---|---|---|
| `/logs/agent/aider.chat.history.md` (`--chat-history-file`, Harbor) | the chat transcript in Markdown | only with `--restore-chat-history`, which Harbor adds when resuming a multi-step task (`resume`); then it is split back into messages and summarised (`compaction.md`). Not used for Terminal-Bench single-step tasks |
| `<repo>/.aider.input.history` | the user's inputs (prompt_toolkit history) | no |
| `<repo>/.aider.tags.cache.v4/` | the repo map's tree-sitter tags (diskcache/SQLite, keyed by path and mtime) | indirectly: a stale cache could change the map; fresh per trial |
| `<repo>/.gitignore` | `.aider*` appended (file created if missing; left untracked) | no: untracked files are not in the repo map |
| `~/.aider/installs.json` | which version+interpreter has run (first run → release-notes offer, synchronous slow imports) | no |
| `~/.aider/analytics.json` | analytics UUID and opt-in state | no |
| `~/.aider/caches/model_prices_and_context_window.json`, `~/.aider/caches/versioncheck` | price map (`{}` when the fetch failed), time of the last version check | indirectly: a model found in the price map would get a context window, which changes the repo-map budget, the summary threshold and `check_tokens` (`prompt-assembly.md` §4) |
| git commits in the task repo | one per applied edit | the diffs go into commit-message requests; the hashes into commit notes |

In a Harbor trial `$HOME` and `/app` are fresh, so nothing carries over. Saving `~/.aider` after a trial
(`HOME_DIRS`) is useful for diagnosis (analytics opt-in, the cached price map), not for memory.
