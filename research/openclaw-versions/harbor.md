# OpenClaw 2026.11.1 under Harbor 0.27.0

Adapter: `harbor/agents/installed/openclaw.py` (Apache-2.0). What it does, what it sends with each configuration, and
what a Mouseion wrapper must change. The board's own subclass (`HFOpenClaw`) is the reference for what was needed in
practice.

## 1. Install

`curl`, `ca-certificates`; nvm 0.40.2; `nvm install 24`; `npm install -g openclaw@<version>` (retries, 20–120 s fetch
timeouts); `openclaw --version`. Version from `--ak version=2026.11.1` (default `@latest`). Setup timeout 1,200 s. The
package is 275 MB unpacked plus dependencies (649 MB `node_modules` here).

The board needed: Node ≥ 24.16 (its Harbor installed 22; 0.27.0 installs 24), sourcing `nvm.sh` with `--no-use`
(a task repo's `.nvmrc` switched Node), and a copy step for the config on hosts without a `/logs/agent` mount.

## 2. Run

1. Harbor writes the merged config **on the host** to `<trial>/agent/openclaw.upload.json` (Python):

   ```json
   {"agents": {"defaults": {"workspace": "."}},
    "gateway": {"mode": "local"},
    "models": {"providers": {"openai": {"baseUrl": "<url>", "apiKey": "${OPENAI_API_KEY}",
                                         "models": [{"id": "kit.glm-5.3-flash", "name": "kit.glm-5.3-flash"}]}}},
    "tools": {"deny": ["message"]}}
   ```

   (`api` is added only with `--api-format`; the `openclaw_config` option is deep-merged first; `disable_web_search`
   adds `group:web` to the denies.)
2. `openclaw setup --baseline --workspace .` in the task's working directory (`/app`): writes the workspace files
   and runs `git init` there (`prompt-assembly.md` §2).
3. `cp /logs/agent/openclaw.upload.json ~/.openclaw/openclaw.json`.
4. `. ~/.nvm/nvm.sh && nvm use 24 && openclaw agent --local --json [--agent main] [--thinking <level>] [--timeout <s>]
   --model openai/kit.glm-5.3-flash --message '<task>' 2>&1 </dev/null | stdbuf -oL tee /logs/agent/openclaw.txt`,
   env `OPENAI_API_KEY` (from `--api-key-name`), `OPENAI_BASE_URL` if set.
5. Copy `agentMeta.sessionFile` to `/logs/agent/openclaw.session.jsonl` (finds nothing in 2026.11: sessions live in
   SQLite).

Options: `reasoning_effort`/`thinking` → `--thinking`; `timeout` → `--timeout`; `openclaw_agent_id` → `--agent`;
`openclaw_config`; `failover_retries` → `auth.cooldowns.rateLimitedProfileRotations`.

## 3. Configurations and what they send

| | A. Harbor as shipped | B. A + `--api-format openai_chat_completions` | C. The board |
|---|---|---|---|
| provider entry | `baseUrl`, `apiKey`, `models: [{id, name}]` | + `api: "openai-completions"` | `api: "openai-completions"`, model `{id, name, reasoning: true, compat: {supportsDeveloperRole: false, supportsReasoningEffort: true}, maxTokens, contextWindow, input}` |
| API | Chat Completions (captured) | Chat Completions | Chat Completions |
| `--thinking high` | **refused**: "Thinking level "high" is not supported for openai/kit.glm-5.3-flash. Use one of: off, ultra." | refused, expected (no `reasoning: true`; not captured) | `reasoning_effort: "high"` |
| `max_completion_tokens` | 8,192 | 8,192 | the entry's `maxTokens` |
| window for compaction | 200,000 assumed | same | the entry's `contextWindow` |
| tools | 13 | 13 | 15 with `input` including `image` (text-only input not captured) |
| first request | 66,523 bytes | (not captured; same shape expected) | 72,893 bytes (with image input, GLM's 131,072/1,048,576) |

## 4. For the user (decision; my recommendation)

Harbor alone can't set the effort: `--ak reasoning_effort=high` makes OpenClaw exit with the error above, so a
recording run "as Harbor starts it" would have to run without thinking. **Recommendation: C**, the board's provider
entry passed as `openclaw_config`, with KIT's real limits for `kit.glm-5.3-flash` (`maxTokens`, `contextWindow`, and
`input: ["text"]` unless KIT takes images) and `--ak reasoning_effort=high`. It is the minimal change that lets the
effort through, it matches the board's OpenClaw row, and it keeps every other default. Without `maxTokens` and
`contextWindow` OpenClaw caps replies at 8,192 and plans for 200,000 tokens. The values for KIT have to be checked
first (the board's 1,048,576 / 131,072 are Z.ai's).

Second decision: the embeddings. OpenClaw will call `/v1/embeddings` on the proxy. Recommendation: let the proxy
forward and record as it does for everything under `/v1` (KIT answers with an error, OpenClaw degrades to keyword
search, the same outcome as the board's refusal), and don't change OpenClaw's memory config.

## 5. What a Mouseion wrapper must change (`MouseionAgent` + `OpenClaw`)

1. **`__TRIAL__` in the config file.** The base URL lands in `openclaw.upload.json`, written by Harbor in Python, not
   by a command. Override `_build_full_openclaw_config` (or the write in `run`) to pass `baseUrl` through
   `self.trial_url()`. `OPENAI_BASE_URL` in the env is handled by the mixin but OpenClaw reads `baseUrl` from the
   config.
2. **The provider entry** of §4 via `openclaw_config` (deep-merged; Harbor keeps a native `baseUrl` only if
   `--base-url` isn't given, so pass `--base-url` and let Harbor fill it).
3. **Effort:** `--ak reasoning_effort=high` (→ `--thinking high`); needs `reasoning: true` in the entry.
4. **Version:** `--ak version=2026.11.1`. `INSTALL_RECORD = ". ~/.nvm/nvm.sh --no-use; nvm use 24 >/dev/null; openclaw --version; npm ls -g openclaw"`.
5. **`HOME_DIRS = ("/root/.openclaw",)`** or the agent user's `~/.openclaw` (state SQLite with the session
   transcript, plugin skills), and the workspace files in `/app` (they stay in the task directory anyway; Harbor
   doesn't clean them).
6. **`POST_EXIT_WAIT`**: none (no request after the last reply in `--local`).
7. **nvm**: source `nvm.sh` with `--no-use` as the board did, if a task has an `.nvmrc`.
8. **Session export**: Harbor's session-file copy finds nothing; for a trajectory, export the session from SQLite
   (the board does it in `HFOpenClaw`), or rely on the proxy's recording.

## 6. What the recording proxy sees

`POST /r/<id>/v1/chat/completions` (streamed, OpenAI SDK headers) and `POST /r/<id>/v1/embeddings` (undici headers),
both with the proxy key; nothing outside `/v1`, no WebSocket, no Responses. No translation needed.
