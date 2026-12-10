# MiniMax Code 0.7.10: side calls

What `mcode` sends besides the main agent's steps, in Harbor's headless run with a custom provider. From the captures,
the jail logs, and runs `m3`/`m8*`/`m9*` where `agent.minimax.cn` was redirected to a local TLS recorder
(`drivers/logfetch.mjs`, `drivers/tlsrec.py`).

## 1. To the model endpoint

| Request | When | Seen |
|---|---|---|
| `POST {base}/responses/input_tokens` | once per process, before the first chat request (concurrently) | every run |
| Checkpoint (compaction) request | before a step when the context passes the trigger (`compaction.md`) | `m4cmp` |
| Sub-agent steps | the model calls `task` | `m5sub` (explore: 9 tools, own developer prompt) |
| Titles, prompt suggestions, memory | none in `exec` runs (`sessionTitle.enabled` defaults true but no title request was sent in any `exec` run) | none |
| `provider add --use` | a connection test of the first model | not used by Harbor (no `--use`) |

Nothing is sent after the last reply. Model-call retries: at most 10 within 300 s (changelog 0.7.10), not exercised.

## 2. To MiniMax (`agent.minimax.cn`, region `cn`, unauthenticated)

At start of `provider add`, `provider remove` and `exec`:

| Request | Purpose (from names) |
|---|---|
| `GET /mavis/api/v1/models-dev/catalog` | the models.dev catalog (a bundled copy is in `assets/models-dev-catalog.json.gz`) |
| `GET /mavis/api/v1/models?region=cn&buildEnv=prod` | MiniMax's managed model list |
| `GET /v1/api/config/web/common_config?filter=agent_desktop_server_content_review&client=desktop` | a content-review setting |

During `exec`, about every 2–3 seconds: `POST /matrix/api/v1/metrics/batch` with `{"service":"local_runtime",
"timestamp":…,"metrics":[counters such as started_total, storage_retention_*; labels appVersion, platform, runtimeMode,
runtimeOwnerKind]}` (10 posts in a 25 s run, `m9a`; none in a 2.4 s run). No prompts or file contents were seen in
them. `MCODE_DISABLE_TELEMETRY=1` (or `DO_NOT_TRACK=1`) turns off usage telemetry and diagnostic uploads (both off by
default unless `telemetry.enabled: true`) but **not** these metrics (`m9b`: also 10). An eval-capture upload
(`/mavis/api/v1/eval/steps/report`, signed, needs a login token) exists; `MCODE_DISABLE_EVAL_CAPTURE=1` turns it off;
without a login it has no token to send.

In the jail all of these ended at refused DNS lookups; the 404 answers of the local recorder changed nothing in the
model requests (same bytes with and without the redirect). What real answers would change is not known.

## 3. Install time (Harbor)

`npm install -g @minimax-ai/code@<v>` runs the package's `postinstall` (`verify-native-install.mjs`), better-sqlite3's
`prebuild-install` (downloads its binding from GitHub) and `@vscode/ripgrep`'s postinstall (downloads `rg` from GitHub);
the nvm installer is fetched from GitHub too. Not model traffic.
