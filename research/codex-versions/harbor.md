# Codex 0.162.1 under Harbor 0.27.0

Adapter: `harbor/agents/installed/codex.py` (Apache-2.0), read in the unpacked wheel. What it does, what each way of
pointing it at our proxy changes on the wire, and what a Mouseion wrapper must do. Not run.

## 1. Install

`install()`: system packages `curl bash nodejs npm ripgrep`; on glibc images nvm 0.40.2 → Node 22 →
`npm install -g @openai/codex@<version>` (musl: plain npm); then `node` and `codex` are symlinked into
`/usr/local/bin`. The version comes from `--ak version=0.162.1` (`self._version`; default `@latest`). npm resolves the
`optionalDependencies` alias `@openai/codex-linux-x64` → `@openai/codex@0.162.1-linux-x64` (sha256 in `README.md`).
Version check: `codex --version` → `codex-cli 0.162.1`.

## 2. Run

`run()` (with `-m openai/kit.glm-5.3-flash --base-url <url> --api-key-name MOUSEION_PROXY_KEY`):

1. `CODEX_HOME=/installed-agent/codex-home` (made agent-owned), `/tmp/codex-secrets/auth.json` =
   `{"OPENAI_API_KEY": "${OPENAI_API_KEY}"}` symlinked to `$CODEX_HOME/auth.json`; env `OPENAI_API_KEY` = the key,
   `CODEX_API_KEY=""`, `OPENAI_BASE_URL=<url>`.
2. `$CODEX_HOME/config.toml` = `toml.dumps` of the effective config (`_build_effective_config`). With no `config`
   option and a base URL, **written in Python, not by a command**:

   ```toml
   model_provider = "openai"
   openai_base_url = "<url>"
   ```

   ("codex 0.118.0 only honors openai_base_url from config.toml, not the env var"). With a `config` option whose
   `model_provider` names an entry in `model_providers`, Harbor instead sets that entry's `base_url` to the URL and,
   if an API format was given, `wire_api = "responses"`. `web_search` is added when the option is set.
3. The command (`exec_as_agent`, cwd = the task's working directory, `/app` on Terminal-Bench):

   ```bash
   if [ -s ~/.nvm/nvm.sh ]; then . ~/.nvm/nvm.sh; fi; CODEX_API_KEY= codex exec \
     --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model kit.glm-5.3-flash --json \
     --enable unified_exec [-c model_reasoning_effort=high] [-c web_search=…] -- '<task>' 2>&1 </dev/null \
     | tee /logs/agent/codex.txt
   ```

   The model name loses its `openai/` prefix (`_resolved_model_name`). Effort: `--ak reasoning_effort=high` →
   `-c model_reasoning_effort=high` (`CodexOptions`, a `Cli` descriptor). `--api-format` accepts only
   `openai_responses` for Codex (`MODEL_CONNECTION.supported_api_formats`); don't pass Hermes's
   `--api-format openai_chat_completions`.
4. `finally`: copy `$CODEX_HOME/sessions` to `/logs/agent/sessions`; then, as root, `rm -rf /tmp/codex-secrets
   /installed-agent/codex-home`.
5. ATIF conversion from the rollout files (`_convert_events_to_trajectory`).

## 3. Three ways to point Codex at the proxy, and what each sends

| | A. Harbor as shipped | B. Custom provider | C. The board's settings |
|---|---|---|---|
| config | `model_provider = "openai"`, `openai_base_url` | `model_provider = "mouseion"`, `[model_providers.mouseion]` `name`, `base_url`, `env_key = "OPENAI_API_KEY"`, `wire_api = "responses"` | B + `web_search = "disabled"`, `[features] multi_agent = false` (the board also: `capabilities.remote_compaction = "unsupported"`, `model_context_window`, `model_catalog_json`) |
| transport | **WebSocket first** (`ws://…/v1/responses`: prewarm + 5 retries), then HTTP for the session | HTTP | HTTP |
| items | + `internal_chat_message_metadata_passthrough` (`turn_id`, `create_time` float, content kinds) | without | without |
| `client_metadata` | + `mcp_attribution` | | |
| tools | 9: 8 functions incl. the `multi_agent_v1` namespace, + hosted `web_search` (`external_web_access: true`) | same 9 | 7 functions |
| compaction | **remote v2** (`compaction_trigger` items, server-written summary): can't work through KIT | local (`compaction.md`) | local |
| first request (compact) | 41,310 bytes | 40,615 | 30,640 |
| proxy must | answer/refuse the WebSocket upgrade; translate `/responses`; flatten a `namespace` tool and drop or emulate `web_search` | translate; flatten the namespace; drop `web_search` | translate |

The board ran C plus a catalog entry (the fallback metadata with the model's real window and input modalities, and
the prompt pre-stripped of plan sections because a catalog turns the stripping off). Without the catalog Codex
assumes 272,000 tokens and compacts at 244,800.

## 4. For the user (decision; my recommendation)

The entry has to pin one configuration, since each sends different bytes. **Recommendation: C without the catalog**
(custom provider, web search off, multi-agent off): it is what the board's Codex row measured apart from the
window, every tool is a plain function the proxy can hand to KIT unchanged, there is no WebSocket and compaction is
local. The catalog is a second decision: without it Codex keeps its own fallback window (the shipped behaviour for an
unknown model); with it the window matches the model but the catalog's prompt must be the stripped one to keep the
same first request. A (as shipped) is the conservative reading of "as Harbor starts it", but it can't compact
through KIT and needs WebSocket handling and two non-function tools in the proxy; B keeps those two tools.

## 5. What a Mouseion wrapper must change (`MouseionAgent` + `Codex`)

1. **`__TRIAL__` in `config.toml`.** The mixin substitutes `__TRIAL__` only in commands and their env; Harbor writes
   the base URL into `config.toml` in Python (`_upload_effective_config`). Override `_build_effective_config` (or
   `_upload_effective_config`) to pass the URL through `self.trial_url()`; `OPENAI_BASE_URL` in the env is already
   handled. Without this every trial records into `recordings/__TRIAL__.jsonl`.
2. **The configuration** chosen in §4, passed as Harbor's `config` option (inline JSON → TOML) or written by the
   wrapper; for B/C the provider's `base_url` is filled by Harbor from `--base-url` when `model_provider` names it.
3. **Effort:** `--ak reasoning_effort=high` (Harbor's own option).
4. **Version:** `--ak version=0.162.1`. `INSTALL_RECORD = "codex --version; npm ls -g @openai/codex"`.
5. **`HOME_DIRS`:** Harbor deletes `$CODEX_HOME` in its own `finally`, before the mixin's `save_artefacts` runs;
   the rollout files survive in `/logs/agent/sessions` (Harbor's copy). To keep the rest (state DBs, installation id,
   shell snapshot), copy `$CODEX_HOME` to `/logs/agent/codex-home` in an override of `run` before calling the
   adapter's cleanup, or append the copy to the run command (`RUN_MARK = "codex exec"`, as `POST_EXIT_WAIT` does).
6. **`POST_EXIT_WAIT`:** none needed: no request follows the last reply (`side-calls.md`).
7. **Optional ground truth:** `CODEX_ROLLOUT_TRACE_ROOT=/logs/agent/codex-trace` in the run env writes Codex's own
   request bodies next to the proxy's record (a second check of the proxy's recording before translation). It adds
   a header (`x-codex-inference-call-id`) to every request; the body is unchanged.

## 6. What the recording proxy needs (plan §3 step 7)

- `POST /r/<id>/v1/responses` with `Accept: text/event-stream`: record the body as received, translate to a streamed
  `POST /chat/completions` on KIT, translate the stream back into the Responses events of
  `request-assembly.md` §7 (`response.created`, one `response.output_item.done` per item with prefixed ids,
  `response.completed` with `id` and `usage`), record what was sent back. Map KIT's `context_length_exceeded`
  rejections to a 400 with `error.code = "context_length_exceeded"`.
- Translation choices that Codex will re-send verbatim (and that the rebuild's replay must reproduce from the
  recording): item ids, item order, where `reasoning_content` goes (`reasoning` item `content` with
  `reasoning_text`, `summary: []`, `encrypted_content: null`), `phase` (absent unless the translator sets it).
- For A only: `GET /r/<id>/v1/responses` with `Upgrade: websocket`: refuse (and record) so Codex falls back to HTTP.
- `client_metadata` keys arrive in a different order per request: the proxy keeps the exact bytes; comparisons
  normalise that object.
