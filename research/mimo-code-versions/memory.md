# MiMo Code 0.1.17: memory between turns and runs

From source (`packages/cli/src/memory/`, `session/llm.ts` `buildMemoryInstructions`, `session/checkpoint*.ts`,
`tool/memory.ts`, `tool/history.ts`, `session/auto-dream.ts`) and the captures. Memory is MiMo's signature feature
("persistent memory, intelligent context management, … self-improvement via dream/distill"); OpenCode 1.x and 2.2.7
have none beyond the session database and AGENTS.md. **In a fresh Terminal-Bench container all of it starts empty**:
the memory root is `$XDG_DATA_HOME/mimocode/memory/` (Harbor: `/logs/agent/mimo/xdg-data/…`), created per trial.

## What exists (all files, all on by default)

| Store | Path (under the memory root) | Written by | Read by |
|---|---|---|---|
| Project memory | `projects/<project_id>/MEMORY.md` (4 sections; `global` outside git) | the checkpoint writer; the agent may edit it directly in listed cases | the agent (`read`, `memory` tool), context rebuilds |
| Global memory | `global/MEMORY.md` | the agent (user-level preferences) | rebuilds (`# Global memory`) |
| Session checkpoint | `sessions/<session_id>/checkpoint.md` (11 sections) | **only** the checkpoint writer | rebuilds |
| Task progress | `sessions/<session_id>/tasks/<id>/progress.md`, `notes.md` | the writer (derived), sub-agents | the writer, the agent |
| Notes scratchpad | `sessions/<session_id>/notes.md` | the agent (its "single legal scratchpad") | the writer, the agent |
| Full-text index | SQLite FTS table in `mimocode.db` | `memory/service.ts` (reconciles files) | `memory` tool (`operation: search`) |
| Trajectories | `mimocode.db` (all sessions, parts, tool calls) | the session store | `history` tool, dream/distill |

## How it reaches the model

- **System prompt:** the `# Memory system` section (`prompt-assembly.md`) explains the files with absolute paths and
  the `<project_id>`/`<session_id>` placeholders, when to edit `MEMORY.md`, the scratchpad rules and an "Active recall
  protocol" (search memory before re-investigating). It is in every main request.
- **User message:** the memory-paths reminder resolves the placeholders for this session.
- **Tools:** `memory` (`search` over the FTS index, scoped by project/session/type) and `history` (search and read
  stored sessions and parts, recover elided content).
- **Side runs:** the checkpoint writer (`side-calls.md` §2) is the only automatic writer during a run.
- **Writes off:** `memory.disable_write: true` in config stops automatic memory writing and dream/distill
  (`memory/write-gate.ts`).

## Between runs

Nothing carries over in our setting: each trial has a new data dir, the project memory is empty, `history` finds only
the current session. On a developer machine the same files would persist across sessions and projects (and
`dream`/`distill` would consolidate them: off by default, `dream.auto`/`distill.auto`, at most every 7/30 days, only for
projects older than that).

## What is re-read per step

The system prompt is frozen per session (`SessionPrefixSnapshot`); AGENTS.md changes, the date and other drift reach
the model only through reminders or a rebuild. The memory files are read by tools on demand, not injected per step.
