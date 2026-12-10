# Codex 0.162.1: memory between turns and runs

Source paths relative to `codex-rs/`. Feature defaults from `features/src/lib.rs` (`default_enabled`).

| Mechanism | Default | What reaches the model | Persists in |
|---|---|---|---|
| **Memories** (`memories`, `ext/memories`, `core/src/context/memory.rs`) | **off** (`Stage::Stable`, `default_enabled: false`) | nothing; when on, extraction and consolidation sub-sessions with their own model calls (`x-openai-subagent: memory_consolidation`, `x-openai-memgen-request`) and a memory block in the prompt | `$CODEX_HOME/memories_1.sqlite` (created even when off) |
| **Goals** (`goals`, `ext/goal`) | **on** | the `get_goal`/`create_goal`/`update_goal` tools; an active goal adds steering items and may start continuation turns when idle (`ext/goal/src/runtime.rs`, `steering.rs`) | `$CODEX_HOME/goals_1.sqlite` |
| **Skills** | system skills always | the skills list in the second `developer` message | `$CODEX_HOME/skills/.system` (re-installed each start), `$HOME/.agents/skills`, `$CODEX_HOME/skills` |
| **AGENTS.md** | read each session | a content part of the environment-context user message | the repo; `$CODEX_HOME/AGENTS.md` |
| **Sessions / rollouts** | written | only on `codex exec resume` | `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl`, `state_5.sqlite`, `thread_history_1.sqlite` |
| History notes, message history | per session | no | `$CODEX_HOME` |

**Within a run** the context is the whole thread (append-only) until compaction (`compaction.md`). **Between runs**
nothing carries over unless the same `$CODEX_HOME` is reused: Harbor creates `/installed-agent/codex-home` fresh per
trial, copies `$CODEX_HOME/sessions` to `/logs/agent/sessions` after the run and then deletes the whole Codex home
(`codex.py` `run`, `finally`). So a Harbor run has no memory between trials, and the `MouseionAgent` mixin's
`HOME_DIRS` tarball (taken after `run` returns) would find the home already gone (`harbor.md`).

To carry memory between trials one would enable `features.memories`, keep `$CODEX_HOME` across trials (a mount, or
copy in/out before Harbor's cleanup), and accept the extra consolidation calls. Not proposed.
