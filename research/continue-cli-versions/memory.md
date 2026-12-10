# Continue CLI 1.5.47: memory

- **Within a run:** the unified chat history (`ChatHistoryService`); compaction replaces it with a summary
  (`compaction.md`).
- **Project instructions:** the first of `AGENTS.md`, `AGENT.md`, `CLAUDE.md`, `CODEX.md` in the working directory,
  plus always-apply rules from `.continue/rules/` and `~/.continue/rules/`, read into the system prompt
  (`prompt-assembly.md`).
- **Skills:** `SKILL.md` files under `.continue/skills`, `.claude/skills`, `~/.continue/skills`, listed in the `Skills`
  tool and read on demand.
- **Sessions on disk:** `~/.continue/sessions/<uuid>.json` (`sessionId`, `title` "Untitled Session",
  `workspaceDirectory`, `history` in the unified format, `usage`) and `sessions.json`; `--resume`/`--fork` would read
  them back. Harbor never passes those.
- **Other state:** `~/.continue/permissions.yaml` (written empty at first start), `~/.continue/logs/cn.log`,
  `~/.continue/index/`, a global context file. The `Read`-before-`Edit` set lives in memory only.
- **Across Harbor trials:** none; each trial starts with an empty `~/.continue`.

Worth keeping from a trial (the wrapper's `HOME_DIRS`): `$HOME/.continue` (session with the full history, `cn.log`).
