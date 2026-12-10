# Cline CLI 3.0.75: side calls and other requests

What a headless Harbor-style run (`cline -P openai-compatible … --json --yolo --thinking high -- <task>`) sends besides
the main loop. From source and the offline capture (marked).

## 1. To the model endpoint

| Request | Happens? | When | Body |
|---|---|---|---|
| **Compaction summary** (`compaction.md`) | in long runs | estimated request ≥ 90% of the 128,000-token input limit (or after a provider context-overflow error) | `<baseUrl>/chat/completions` with the summariser system prompt `Summarize the provided coding session into a concise continuation note with detailed next steps.`, one user message (the summary request with the serialised transcript), `max_tokens` 8,192, thinking off where the model allows it (`preferThinkingOff`), no tools |
| Retries | on 429/5xx/network, empty replies | request start: AI SDK `maxRetries` 3; empty-response middleware | identical bodies |
| Title, probes, `/models`, token counting | **no** | the session title is the prompt's first characters (captured: `metadata.title` in the session JSON) | — |
| Subagents, teams, web fetch, skills | **no** in yolo mode (preset disables them) | — | — |

## 2. To other hosts (not through the proxy)

Seen in the offline capture (refused by the jail) or in source:

| Request | When | Effect on the model's bytes |
|---|---|---|
| `data.cline.bot` (feature flags / product telemetry; cache in `~/.cline/data/cache/feature-flags.json`) | start [captured] | none seen (empty flags; flags could gate features remotely: not traced) |
| `otel.cline.bot` (OpenTelemetry export) | start, during, at exit [captured, also from `cline auth`] | none |
| `https://registry.npmjs.org/cline/<tag>` (auto-update check) | start, only when the CLI runs from an npm/pnpm/yarn/bun global install (Harbor's case) and `CLINE_NO_AUTO_UPDATE` is unset | none; a newer version is installed with `npm update -g cline --tag <tag>` after the run |

## 3. For the recording

- Every model request goes to `<base>/chat/completions` with `Authorization: Bearer` (the recorder's existing path).
- Nothing after the final reply: the run ends inside the turn that called `submit_and_exit` (or on the mistake limit),
  so no post-exit wait is needed. Telemetry flushes at exit go elsewhere.
- Per-run files: `~/.cline/data/sessions/<id>/<id>.json` and `.messages.json` (Harbor copies the latest session dir to
  `/logs/agent/sessions/`), `~/.cline/data/db/sessions.db`, logs in `~/.cline/data/logs/`. Checkpoints are on by default
  (`CLI_DEFAULT_CHECKPOINT_CONFIG`): workspace snapshots, not model traffic (not traced).
