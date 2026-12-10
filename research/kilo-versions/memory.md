# Kilo CLI 7.8.32: memory between turns and runs

From source (`packages/kilo-memory/`, `packages/opencode/src/kilocode/memory/`, `kilocode/system-prompt.ts`,
`kilocode/tool/memory-recall.ts`, `kilocode/board/`, `kilocode/session/goal/`). OpenCode 1.x and 2.2.7 have no memory
beyond the session database and AGENTS.md; Kilo adds three mechanisms. **None carries anything into a fresh
Terminal-Bench container**: each trial starts with an empty `$XDG_DATA_HOME`.

## Kilo Memory (off by default)

A per-project memory store (`kilo-memory`): `project.md`, `environment.md`, `corrections.md`, session digests and
typed records under the project's memory root, with a `state.json` whose `enabled` defaults to **false**
(`MemorySchema.create()`); it is switched on by scaffolding it (the `/memory` command or the extension).

When enabled it changes the wire in three ways:
1. **System prompt:** a guidance paragraph (`The following Kilo memory blocks are saved project memory …`, 15 lines)
   and the saved blocks, after the environment (`KilocodeSystemPrompt.memoryBlocks`).
2. **Tools:** `kilo_memory_save` and `kilo_memory_recall` are offered.
3. **Side requests:** at turn close (`MemoryTurn.close` → `MemoryCapture.turn`) a digest/typed-capture request to
   the session model (or `memory_model` from config) summarizes the turn into memory, throttled by an interval and
   an idle-flush timer (`memory.idleSettle()`); interrupted turns record a non-model fallback digest.

None of this happens in `kilo run` with a fresh data directory (no memory requests in any capture).

## `kilo_local_recall` (always offered)

A tool over this machine's own Kilo history (`$XDG_DATA_HOME/kilo/kilo.db`, transcripts of earlier sessions):
`mode=search|read`. In a fresh container the only session is the current one; the tool can't reach anything the
model hasn't seen. Its description is part of every request.

## Board and goals (within a run)

- **Board** (`board_post`, `board_read`, the board instructions in the system prompt): a store shared by the main
  agent and its `task` children during the session. Single-agent runs don't touch it.
- **Goals** (`goal`, `goal_report`, `kilocode/session/goal/`): a goal-driven loop (`kilo run --command goal`) that keeps
  prompting until the goal is reported done. Not used by a plain `kilo run -- <task>`.

## What is re-read per step

The system prompt (date, AGENTS.md/CLAUDE.md, skills) is rebuilt before every request; the `<environment_details>` of
each user message is fixed at its creation time; the session database stores the history the next request is built
from. `--continue`/`--session` (not used by our wrapper) resume a stored session.
