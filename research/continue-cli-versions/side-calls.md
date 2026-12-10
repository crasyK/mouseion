# Continue CLI 1.5.47: side calls

Every capture logged its connections in the jail; with `drivers/dnslog.cjs` preloaded, every DNS lookup and every
`http(s).request`/`fetch` URL was logged with its call site.

## To the model endpoint

| Request | When |
|---|---|
| main turn | each loop iteration |
| compaction summary | when the estimate crosses the threshold, before a request or after tool results (`compaction.md`); an ordinary streamed turn of the same conversation |

Nothing else: **no title** (sessions stay "Untitled Session"), no model list, no probe, no request after the last
reply. The headless loop has a title call (`ChatDescriber.describeWithBaseLlmApi`: a non-streamed request with the
describer prompt and `max_tokens`), but it sets `isFirstMessage = false` before passing
`firstAssistantResponse: isFirstMessage && !resume`, so the flag is always false and the call never happens (checked:
one request in `text`). `--beta-subagent-tool` (off) would add subagent conversations.

## Retries

OpenAI SDK (`maxRetries` 2: 408, 409, 429, 5xx, connection errors; `x-stainless-retry-count` 1, 2) inside the CLI's
`withExponentialBackoff` (up to 10 retries for 429/502/503/504, network error codes, `server_error`/
`rate_limit_exceeded`; 1 s × 1.6ⁿ with jitter, ≤ 30 s). Bodies identical. Seen: 500 → retry after 0.39 s, 429 → retry
after 1.21 s, 400 → run ends (exit 1).

## Outside the endpoint

- **`GET https://api.continue.dev/cn/info?id=<machine id>`** at module load (`version.ts`: `getLatestVersion()` runs at
  import). The id is `node-machine-id`'s `machineIdSync()` (SHA-256 of the OS machine id). The answer's `version` would
  only feed the update notice; headless mode never auto-updates. No switch turns the request off; failures are logged
  at debug level. In the jail: one refused lookup of `api.continue.dev`.
- **OTel metrics** only if `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` or
  `OTEL_METRICS_EXPORTER` is set, and `CONTINUE_METRICS_ENABLED`/`CONTINUE_CLI_ENABLE_TELEMETRY` don't say 0. No
  PostHog in the bundle.
- **Hub** (`api.continue.dev`) only for hub slugs (`--config owner/pkg`, `--rule`, `--mcp`, `--model`, `--agent`), a
  saved login, or no local config at all; and for `${{ secrets.X }}` not found in the environment or `.env` files.
- `Fetch` tool: whatever URL the model asks for.
- A `.env` file in the working directory is loaded into the environment at start-up (`dotenv.config()` in `env.ts`):
  a task's `/app/.env` could set `CONTINUE_*` or `OTEL_*` variables.
