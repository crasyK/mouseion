# OpenClaw 2026.11.1: requests besides the main turn

From the offline captures (every request recorded before it failed) and the source.

## 1. To the model endpoint

| Request | When | Body | Notes |
|---|---|---|---|
| `POST <baseUrl>/embeddings` | memory index sync at session start ("startup catch-up", file watch) and on `memory_search`; re-index when indexed Markdown files change | `{"model":"text-embedding-3-small","input":[<chunks>]}` (1,222 bytes here: chunks of the workspace's `USER.md`) | same base URL and key as the model (the `openai` provider's); headers `Content-Type: application/json`, `Authorization`, `accept: */*`, `user-agent: undici`. Three attempts 0.5 s and 1.1 s apart ("embeddings retryable error"), then "sync failed"; memory search falls back to keyword search. The board saw it refused in 66% of trials (1.2 per such trial, 78% mid-run) |
| `POST <baseUrl>/chat/completions` (retry) | after a failed model call | grown by a continuation and a runtime-context message | `request-assembly.md` §5 |
| summary requests | compaction | separate fresh context | `compaction.md` |
| chat calls naming other models | model-fallback chain or tools that pick a model (`gpt-6-astra`, bare `deepseek-ai` on the board, 30 trials) | — | the board's meter refused them; none in this capture |

**Mid-run embeddings** come from the workspace being the task directory: the indexer covers `MEMORY.md`, `USER.md`
and `memory/**/*.md` there (docs `concepts/memory.md`), so a model that writes or edits those re-embeds them.

**The first model call waits for memory.** In the capture the "system-prompt" preparation stage took 79.6 s while the
memory catch-up (embeddings against a refusing endpoint) ran into its worker timeout; under a fast refusal (an HTTP
error from the proxy) this is short. A slow or hanging `/embeddings` delays every trial's first call.

## 2. After the last reply

Docs (`concepts/compaction.md`): "One-shot `openclaw agent --local` commands skip optional post-turn work". No title
or summary call was found. When a trial ends inside a compaction, the summary is its last call (board, 4.7% of
trials). **No `POST_EXIT_WAIT` is needed.**

## 3. Other hosts

None observed during `setup` or `agent` in the capture (no request to npm, GitHub, ClawHub or telemetry; every
undici request and every `http(s).request` was recorded). Web search is "supported but not configured"; `web_fetch`
(a deferred tool) would fetch URLs the model chooses.

## 4. Local processes

`openclaw setup` writes the workspace files, runs `git init` in the workspace, creates `~/.openclaw/` (state SQLite,
agent sessions, plugin skills). The agent starts worker threads (memory indexer, turn worker; 38 Node
processes/workers loaded the preload across setup and agent).

**Update 2026-11-26:** see README.md, "Corrections and additions" (OpenClaw's own loop run offline).
