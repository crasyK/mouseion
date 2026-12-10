# Goose 1.61.1: memory between turns and runs

**None that reaches the model in a Harbor run.**

- Platform extensions with memory-like roles are not active in a recipe run: `chatrecall` (search past sessions,
  `default_enabled: false`), `tom` ("Top Of Mind", default enabled but contributed nothing to the prompt or tools in
  `s1`), `summarize` (off). The `todo` extension's notes persist across turns and compaction within the session and
  are shown in each `<turn-context>`.
- Sessions are stored in a SQLite database under `XDG_DATA_HOME` (Harbor: `/logs/agent/goose/xdg-data`), with
  conversation, usage and the session name; the session id `YYYYMMDD_N` counts sessions per day in that database. A
  fresh container starts at `_1`. `--resume` is not used.
- Hints files (`AGENTS.md`, `.goosehints`) in the cwd go into the system prompt (`prompt-assembly.md`).
- `~/.config/goose/config.yaml` (Harbor writes it) and any `custom_providers/*.json`.
