# dsh 0.2.2-rc.1: memory

**No memory between runs in our setup.** The headless bundle has no memory plugin (no auto-memory, no extraction agent,
no memory tool). What persists:

| What | Where | Read back into a request? |
|---|---|---|
| Session log (every event, zstd JSONL v4) | `$DSH_HOME/sessions/<cwd-slug>/session-<id>/` | only with `--session-id` (resume), which our wrapper never passes |
| Session projection cache, storages | `$DSH_HOME/storages/` | no |
| Profile (`profiles/headless/`), anonymous user id | `$DSH_HOME/` | no (the id is not in any request) |
| Spill files (full tool outputs) | spill store under `$DSH_HOME` | only if the model reads them with a tool |
| Goals, todos | session state (`create_goal`, `todo_write`) | within the run, through tool results |
| Instruction files | `AGENTS.md` / `CLAUDE.md` in the workspace, `$DSH_HOME/AGENTS.md`, `~/.agents/AGENTS.md` | yes, as a reminder message (`prompt-assembly.md` §4); none exist in a Terminal-Bench container with a fresh `DSH_HOME` |
| Skills | `skill-filesystem` roots | the `skill` tool lists none when none are installed |

Within a run, context is managed only by compaction (`compaction.md`) and the spill policy (`tool-results.md`).
A fresh `DSH_HOME` per trial (the board's `/tmp/hlb-dsh-home`, ours `harbor.md`) guarantees no carry-over.
