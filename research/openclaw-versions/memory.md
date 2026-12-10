# OpenClaw 2026.11.1: memory

From the docs (`docs/concepts/memory*.md`, `memory-search.md`, `dreaming.md`), `extensions/memory-core`,
`extensions/openai/embedding-provider.ts` and the captures.

| Part | What | Reaches the model | Persists in |
|---|---|---|---|
| Workspace files | `AGENTS.md`, `SOUL.md`, `IDENTITY.md`, `USER.md`, `BOOTSTRAP.md` (written by `openclaw setup`), `MEMORY.md` and `memory/YYYY-MM-DD*.md` when the agent writes them | the bootstrap files are injected into the system prompt every request (`prompt-assembly.md`); `MEMORY.md` is loaded at session start; daily notes only through tools | the workspace = **the task directory under Harbor** |
| Memory search (`memory_search`, `memory_get`, deferred tools via `dispatch_action`) | hybrid search over `MEMORY.md`, `USER.md`, `memory/**/*.md`: SQLite FTS + vectors; embeddings from the `openai` provider (`text-embedding-3-small`) by default | search results as tool output | `~/.openclaw/…` SQLite index |
| Memory flush before compaction | a reminder turn to save notes before compacting | a model turn | the files |
| Dreaming | background consolidation of daily notes into `MEMORY.md` (`DREAMS.md` diary) | its own model calls | the workspace |
| Sessions | transcripts and state in SQLite (`~/.openclaw/state/openclaw.sqlite`, `agents/main/…`); Harbor's session-file copy finds nothing (the board's note: `agentMeta.sessionFile` is a key, not a file) | `sessions_*` tools | `~/.openclaw` |
| Skill workshop | learned skills (`skill_workshop`) | the skills list | `~/.openclaw` / workspace `skills/` |

**Embeddings on our endpoint.** With Harbor's config the memory embedder uses the model provider's `baseUrl` and key,
so the recording proxy gets `POST /r/<id>/v1/embeddings` for `text-embedding-3-small`; KIT does not serve that model
(unverified) and the board's meter refused them. OpenClaw then degrades to keyword search ("A memory subsystem that is
down degrades recall quality; it never eats a turn"). Options: refuse (as the board), forward to KIT (fails the same
way), or point `memory.search.provider` elsewhere / turn memory search off in the wrapper config (a deviation).

**Between trials** nothing carries over: each Harbor trial has a fresh container, `~/.openclaw` and workspace. To
carry memory, keep `~/.openclaw` and the workspace's `MEMORY.md`/`memory/` across trials (and the embeddings would
need a working embedding endpoint). Not proposed.

**One-shot runs**: `openclaw agent --local` skips optional post-turn work (memory flush, dreaming) per the docs; the
memory catch-up at session start does run (captured: embeddings before the first model call).
