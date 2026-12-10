# MiniMax Code 0.7.10: memory

- **Off in Harbor's runs.** `provider add` writes a fresh `config.yaml` with `memory: {enabled: false, v2_enabled: true,
  v2: {writeEnabled: false, recallEnabled: false}}`; Harbor copies it into `harbor-config.yaml`. The system prompt's
  memory section (`{{#if memory.enabled}}`) is absent; no memory tools, no recall or extraction requests. (The built-in
  defaults would enable memory v2 with writing and recall; the generated file overrides them.)
- **Skills evolution, proactive memory, daily digest:** off by default or in the generated config; none seen.
- **Sessions:** SQLite under `$MINIMAX_DATA_DIR/v2/sqlite`, session folders with snapshots and tool outputs under
  `v2/sessions/<date>/…`; `--continue` (Harbor's resume option) reloads the latest. A fresh trial starts empty.
- **Between runs:** nothing in a fresh container. On a reused data directory: sessions, config, observability logs
  (`v2/observability/mcode/*.jsonl`, local).
- **Data contribution:** `dataContribution.enabled: true` is written by default (`side-calls.md`): a setting about
  contributing data to MiniMax; nothing was uploaded without a login.
