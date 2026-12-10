# Harbor 0.27.0 and Qwen Code 0.25.2

Source: the `harbor==0.27.0` wheel (Apache-2.0), `harbor/agents/installed/qwen_code.py` (unpacked copy in the
2026-11-25 scratchpad, `hermes-r/harbor-0.27.0-x/`), `node_install.py`, `base.py`, `agents/base.py`, `cli/jobs.py`;
the board's own subclass `HFQwenCode` (`hlb/harbor_ext/agents.py`) and `harness_settings.json` for contrast. Nothing
was run under Harbor.

## 1. Install

```bash
set -euo pipefail; curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.2/install.sh | env -u NODE_VERSION bash && \
  export NVM_DIR="$HOME/.nvm" && \. "$NVM_DIR/nvm.sh" || true && … && nvm install 22 && nvm alias default 22 && npm -v && \
  npm install -g @qwen-code/qwen-code@<version> && qwen --version
```

`curl` is ensured first. `<version>` is the `version` agent kwarg (`--ak version=0.25.2`), else `@latest`. The package
is self-contained (`dependencies: {}`; optional native modules: node-pty, clipboard, sharp, audio-capture), so the
pin is exact: tarball sha256 `4ff46c2e…cf25`. Node 22 from nvm (the package requires `node >=22.0.0`). `get_version_command`:
`. ~/.nvm/nvm.sh; qwen --version`.

## 2. Model connection

`MODEL_CONNECTION`: provider `openai`, Chat Completions only. `-m openai/<m>` (or `qwen/<m>`) with `--base-url <url>`
gives the env `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL=<m>` (the part after the provider). Without a model
it falls back to `qwen3-coder-plus`. A provider other than `openai`/`qwen` needs a base URL.

## 3. Run

```bash
. ~/.nvm/nvm.sh; qwen --yolo --auth-type openai --model "$OPENAI_MODEL" --openai-api-key "$OPENAI_API_KEY" \
  --openai-base-url "${OPENAI_BASE_URL:-https://api.openai.com/v1}" --chat-recording [--continue ]--prompt=<task, shlex-quoted> \
  2>&1 | stdbuf -oL tee /logs/agent/qwen-code.txt
```

- The task text arrives verbatim as `--prompt=` (trailing newline kept; a shell `$(cat …)` would strip it).
- stdin is not a terminal and not read for the prompt; stdout is piped (non-interactive, plain text output).
- **Settings:** `~/.qwen/settings.json` is written only when the agent has a native `config` (Harbor job config,
  `config_source`) or MCP servers: `json.dumps(settings, indent=2)`, `chmod 600`. Otherwise Qwen starts with no
  settings file and creates `~/.qwen/` itself (`output-language.md`, `installation_id`, `projects/`, caches).
- Skills: `skills_dir` is copied to `~/.qwen/skills/` (then listed in the first user message's skills part).
- After the run, `~/.qwen/projects/` is copied to `/logs/agent/qwen-sessions/` (chats, memory, extraction cursor);
  `populate_context_post_run` converts the main chat JSONL (and subagent transcripts) to ATIF. It reads
  `functionResponse.response.output` only, so failed calls (`response.error`) appear empty.
- Capabilities: `base_url`, `atif`, `resume`, `skills`, `mcp_servers`, `native_config`; **not `reasoning_effort`**:
  `harbor run --effort high` is refused for this agent ("does not support reasoning_effort").
- The process exits after the post-answer memory extraction finishes (≤ 2 min), so Harbor's command already contains
  every model request.

## 4. What the board changed (`HFQwenCode`)

Before Harbor's run, a `node -e` script merges into `~/.qwen/settings.json`: `model.generationConfig.contextWindowSize
= <window>`, `samplingParams = {reasoning_effort: <effort>, max_tokens: <longest reply>}`, `modalities = {image: true}`
or `{}`. On 2026-10-18 (the sample trial) only the effort had an effect on the bytes we checked (`max_tokens` 32,000,
window 200,000 assumed); from 2026-11-07 window and output were set. The board's settings put `samplingParams` first,
hence `reasoning_effort` before `max_tokens` in its bodies, as in ours.

## 5. What Mouseion's wrapper must change, and why

| Change | Why |
|---|---|
| Base URL `http://192.0.2.1:8788/r/__TRIAL__/v1` through `MouseionAgent` (env `OPENAI_BASE_URL` and the command both carry it; the mixin rewrites both) | one recording per trial |
| **Effort high:** give the adapter a native config `{"model":{"generationConfig":{"samplingParams":{"reasoning_effort":"high"}}}}` (wrapper overrides `_load_base_settings`, so Harbor's own `_upload_settings` writes it) | Qwen sends no `reasoning_effort` without it, and Harbor's `--effort` is refused. This is exactly what the board's sample trial sent (`reasoning_effort` key, nothing else changed) |
| **Keep** the window and output limit as shipped (200,000 assumed, 32,000) | conservative: the brief's "as Harbor starts it"; setting `contextWindowSize`/`max_tokens` (as the board did later) is the user's choice (README, "For the user") |
| `HOME_DIRS = ("/root/.qwen",)`, or `$HOME/.qwen` | sessions, memory files, extraction cursor, settings, catalog cache |
| `INSTALL_RECORD = ". ~/.nvm/nvm.sh; qwen --version; npm ls -g @qwen-code/qwen-code"` | what was installed |
| `RUN_MARK = "qwen --yolo"`, `POST_EXIT_WAIT` empty | the extraction session finishes inside the command |
| Optional: `QWEN_CODE_MODELS_DEV=off` | pins the model catalog to the bundled snapshot; for `kit.glm-5.3-flash` it changes nothing (no match either way), so leave it unset to stay as shipped |

The models.dev fetch and Aliyun RUM telemetry leave the container directly (`side-calls.md` §2); Terminal-Bench
containers have internet, so they succeed there, unlike in our offline capture. Neither changes the model's bytes for
this model id.
