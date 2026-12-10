# Codex 0.162.1: requests besides the main turn

From the trace log of the offline captures (`RUST_LOG=trace`, every attempt failed with `EACCES` before leaving the
machine) and the source. Times are from one capture.

## 1. To the model endpoint

| Request | When | Provider | Notes |
|---|---|---|---|
| `GET ws://<base>/responses` (WebSocket upgrade) | at session start (prewarm: a `response.create` with `generate: false`, i.e. the whole first prompt without a reply) and for the first turn | built-in `openai` only | 14 attempts in the capture (1 prewarm + 5 stream retries, each with transport retries), then "Falling back from WebSockets to HTTPS transport" for the rest of the session. Behaviour against a server that answers the upgrade with an HTTP error was not observed |
| `POST <base>/responses` | each model call | all | the main turn; retries per `request-assembly.md` §8 |
| `POST <base>/responses` with `compaction_trigger` items (remote compaction v2) | at the compaction point | built-in `openai` (and Azure) | OpenAI's server writes the summary; KIT can't (`compaction.md` §4) |
| `GET <base>/models?client_version=0.162.1` | model discovery | **not sent** here: with an API key it runs only for the built-in provider *without* a base URL, or when `model_catalog_url` is set (`model-provider/src/models_endpoint.rs` `supports_api_key_models`) | none in the captures |
| title, summary, memory, review calls | — | — | none: no title generation in exec; memories off by default; no guardian/auto-review with approval `never` |

After the last reply `codex exec` prints the final message and exits; no request follows. **No `POST_EXIT_WAIT`
is needed.** Sub-agents (`multi_agent_v1`) would add their own `/responses` streams on the same endpoint.

## 2. To other hosts (not the model endpoint; the proxy never sees them)

| Request | When | Effect if it fails |
|---|---|---|
| `git ls-remote https://github.com/openai/plugins.git` (a `git` subprocess), then `GET https://api.github.com/repos/openai/plugins`, then `GET https://chatgpt.com/backend-api/plugins/export/curated` | curated-plugin sync at startup (`core-plugins` `startup_sync`) | logged, ignored |
| `GET https://chatgpt.com/backend-api/plugins/featured?platform=codex` | featured-plugin cache warm-up | logged, ignored |
| remote installed-plugin bundle sync | startup | refused locally with an API key ("chatgpt authentication required for remote plugin catalog") |
| `POST https://ab.chatgpt.com/otlp/v1/metrics` | OTLP metrics export | logged, ignored |
| analytics events | `analytics_enabled: true` appears in the turn metadata; the sender wasn't traced | — |

In a Harbor container with internet these succeed or fail independently of the run. Source says none of them
changes the prompt or tools for an API-key login (apps and tool suggestions need a ChatGPT login;
`include_plugin_usage_instructions` is false in the fallback metadata), unverified live. They do carry the
installation id and session metadata to OpenAI; turning them off (`analytics.enabled = false`, OTEL exporter
`none`, `features.plugins = false`) would be a deliberate deviation, not done by Harbor.

## 3. Local processes at start

A shell snapshot (the user's shell run as a login shell to capture its environment, `core/src/shell_snapshot.rs`),
the `codex-code-mode-host` helper, SQLite state in `$CODEX_HOME` (`state_5.sqlite`, `goals_1.sqlite`,
`memories_1.sqlite`, `logs_2.sqlite`, `thread_history_1.sqlite`, `queue_1.sqlite`), the system skills copied into
`$CODEX_HOME/skills/.system`, PATH helper aliases under `$CODEX_HOME` (refused under `/tmp`, so the capture warned
"could not create PATH aliases"; under Harbor's `/installed-agent/codex-home` they are created).
