# Prospero 0.24.0: memory and instructions

- **Project memory:** `~/.local/state/prospero/memory/<munged cwd>/`, index `MEMORY.md` shown in the prompt; the
  `memory` tool writes notes. Each trial starts with an empty state directory, so the index is always
  `(empty: no memories yet)`; a memory written mid-run produces a notice (from the world log in the replay).
- **Instructions:** `~/.config/prospero/AGENTS.md` and AGENTS.md/CLAUDE.md from `/` down to the cwd, in the prompt's
  Instructions section; a change mid-run is a notice.
- **Sessions:** `~/.local/state/prospero/sessions/<id>/events.jsonl` (every attempt, reply, tool start/end, nudge,
  notice, todo list) and `out/<call>.log` (raw outputs). The wrapper saves both (home.tgz); the world log is built
  from them (`checks/to_world.py`).
