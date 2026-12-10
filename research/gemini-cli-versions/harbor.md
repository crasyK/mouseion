# Gemini CLI 0.71.1 under Harbor 0.27.0

Source: `harbor/agents/installed/gemini_cli.py` (sha256 `e80019538b90ecf37d81c5c503156c5fa2da839056e9632d933948b52c9fd7a0`),
`node_install.py`; the exact commands were printed by running the adapter against a stand-in environment
(`drivers/harbor_cmd.py`, nothing executed) with `model_name=gemini/kit.glm-5.3-flash`,
`base_url=http://192.0.2.1:8788/r/__TRIAL__/v1`, `model_api_format=google_generate_content`,
`reasoning_effort=high`, version `0.71.1`.

## 1. What the adapter does

| Step | Command / effect |
|---|---|
| install | `curl` ensured; nvm (`NVM_VERSION`) + `nvm install 22` (latest 22.x at install time) + `npm install -g @google/gemini-cli@0.71.1`; then `gemini --version` |
| configure | `~/.gemini/settings.json` = `{"experimental": {"skills": true}}` |
| run, settings | overwritten with `json.dumps(config, indent=2)` (no trailing newline): `security.auth.selectedType: "gemini-api-key"` (pinned because headless auto-detection breaks with a custom base URL), `modelConfigs.customAliases["runtime-kit.glm-5.3-flash-high"] = {modelConfig: {model: "kit.glm-5.3-flash", generateContentConfig: {thinkingConfig: {includeThoughts: true, thinkingLevel: "HIGH"}}}}`, `experimental.skills: true` (`drivers/harbor-settings.json`) |
| run, env | `GEMINI_CLI_TRUST_WORKSPACE=true` (else `--yolo` is overridden in an untrusted folder), `GEMINI_API_KEY=<key>`, `GOOGLE_GEMINI_BASE_URL=<base_url>` |
| run, command | `mkdir -p /logs/agent; . ~/.nvm/nvm.sh; gemini --yolo --model=runtime-kit.glm-5.3-flash-high --prompt=<task, shell-quoted> 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/gemini-cli.txt` |
| after | copy the newest `~/.gemini/tmp/*/chats/session-*.json(l)` to `/logs/agent/gemini-cli.trajectory.json(l)`; `rm -rf /tmp/gemini-secrets ~/.gemini/oauth_creds.json` |
| ATIF | converts the session file (thoughts as `subject: description`), cost from pricing |

Notes:

- **Model name:** the adapter strips a `provider/` prefix and accepts only `google`, `gemini`, `vertex_ai` (else
  "Gemini CLI backend 'openai' is unsupported"). `openai/kit.glm-5.3-flash` (the other entries' form) fails; use
  `gemini/kit.glm-5.3-flash`.
- **API format:** only `google_generate_content` is supported (`MODEL_CONNECTION`); passing `openai_chat_completions`
  fails.
- **Effort:** `reasoning_effort ∈ {minimal, low, medium, high}`; rejected for names containing `2.5`; `minimal` only for
  "flash" names. `high` works for `kit.glm-5.3-flash` and becomes `thinkingLevel: "HIGH"`. Without effort Harbor writes
  no alias and the run sends `chat-base` sampling defaults (`request-assembly.md` §3).
- **Base URL:** passed through unchanged as `GOOGLE_GEMINI_BASE_URL`; the CLI appends `/v1beta/models/…`.
- `--sandbox`, skills (`~/.gemini/skills`), MCP servers and `disable_web_search` (excludes `google_web_search`,
  `web_fetch`) are optional kwargs, unused here.

## 2. What our wrapper must change, and why

| Change | Why |
|---|---|
| model `gemini/kit.glm-5.3-flash`, `--model-api-format google_generate_content` (or the adapter's default) | the adapter rejects other providers/formats |
| the proxy must accept **`x-goog-api-key`** as the key header, and must not record it | the CLI sends the key there, not in `Authorization`; today's recorder only checks `Authorization` (would answer 401) and records every other header (would write the key into the recording). Alternative: `GEMINI_API_KEY_AUTH_MECHANISM=bearer` sends `Authorization: Bearer`, but changes the wire (a deviation; not recommended) |
| the proxy must route `…/r/<trial>/v1/v1beta/models/<model>:streamGenerateContent?alt=sse` and `…:generateContent` and translate them (`request-assembly.md` §7) | KIT serves no generateContent (405, checked 2026-11-25). Option: pass the base URL without `/v1` (`http://192.0.2.1:8788/r/__TRIAL__`) so paths read `/r/<trial>/v1beta/models/…` |
| `HOME_DIRS = ("/root/.gemini",)` | session JSONL, `installation_id` (the header's UUID), `tool-outputs/` (masked and truncated outputs), `projects.json` |
| `INSTALL_RECORD = "gemini --version; npm ls -g @google/gemini-cli; node --version"` | the Node version is in two skill paths of the system prompt and in a header |
| `POST_EXIT_WAIT`: none | nothing is sent after the last reply |
| keep `reasoning_effort=high` through Harbor's kwarg | it is the adapter's own effort route |
| keep telemetry and web tools as shipped | conservative; see README "For the user" |

The adapter can be pointed at the proxy and can set the effort; the only blocker is the proxy's generateContent
support (translation + `x-goog-api-key`).

## 3. Version pinning

`--ak version=0.71.1` (as `record-hermes.sh` passes Hermes's version) → `npm install -g @google/gemini-cli@0.71.1`
(checked with `harbor_cmd.py`) (Harbor's default is `@latest`). The CLI has
no self-update in headless mode (no update check seen offline).
