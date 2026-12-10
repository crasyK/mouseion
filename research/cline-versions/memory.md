# Cline CLI 3.0.75: memory

Source: tag `cli-v3.0.75`, `apps/cli/src/runtime/prompt.ts`, `sdk/packages/core` (rules, session storage), the offline
capture.

- **No memory tool, no memory between turns** beyond the history.
- **Rules files** are read at start into the system prompt (`# Rules`): workspace `AGENTS.md` (captured), `.clinerules`
  files/folder, global rules under `~/.cline`. A fresh Terminal-Bench `/app` usually has none; some task repos do ship an
  `AGENTS.md`, which then enters the prompt.
- **Sessions** are stored per run (`~/.cline/data/sessions/<id>/`, `sessions.db`); a later run reads them only with
  `--id` (interactive). Harbor's containers are fresh per trial, so nothing carries over.
- **Task notes**: the system prompt mentions "task notes", but no notes tool is declared in yolo mode.
