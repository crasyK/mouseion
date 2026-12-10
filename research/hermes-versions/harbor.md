# Harbor 0.27.0: how it installs, configures and runs Hermes Agent

Source: the `harbor==0.27.0` wheel from PyPI (sha256 `79c4eea06e02229e36d85a584b447c907f936b52c02368ded9d0a1bb27bd3a00`,
Apache-2.0), read unpacked; the adapter is `harbor/agents/installed/hermes.py` (761 lines). Supporting files:
`harbor/agents/installed/base.py`, `harbor/agents/agent_auth_resolution.py`, `harbor/models/model_api_format.py`,
`harbor/cli/trials.py`, `harbor/cli/jobs.py`. Hermes side: tag `v0.22.6`. Line numbers are the wheel's and the tag's.
Nothing was run.

For contrast, the Harness Leaderboard's own adapter (`hlb.harbor_ext.agents:HFHermes`, seen in the board's
`trial.log` for 0.22.1) is a different class with a different config; it is noted where it differs.

## 1. Install (`Hermes.install`, `hermes.py:286-302`)

1. `ensure_system_dependencies(environment, ("curl", "git", "ripgrep", "xz"))` (as root).
2. As the agent user, one shell command:

   ```bash
   set -euo pipefail; curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh \
     | bash -s -- --skip-setup --branch <version> && export PATH="$HOME/.local/bin:$PATH" \
     && export HERMES_HOME="${HERMES_HOME:-/tmp/hermes}" \
     && mkdir -p "$HERMES_HOME" "$HERMES_HOME/sessions" "$HERMES_HOME/skills" "$HERMES_HOME/memories" && hermes version
   ```

   - **Version pin:** `--branch <version>` is Harbor's `version` agent kwarg verbatim (`--ak version=...`); the tag is
     `v0.22.6`, so the kwarg must be `v0.22.6` (the board passed `v0.22.1`). With no version, `--branch` is omitted
     and the installer's default channel applies.
   - **The installer is not pinned:** it is fetched from `main` at trial time, so its behaviour can drift even when
     the Hermes checkout is pinned. At the tag, `scripts/install.sh` clones with `git clone --filter=blob:none
     --branch "$BRANCH"` (`:907-920`), resolves Python 3.14 with uv (`:1005`), and prepares `$HERMES_HOME`
     (`:1135-1145`: `cron sessions logs pairing hooks image_cache audio_cache memories skills`, `.env`, and
     `config.yaml` from `cli-config.yaml.example` if none).
   - **Two homes:** `HERMES_HOME` is not set while the installer runs (the adapter exports it only afterwards), so the
     installer installs into and seeds `~/.hermes` (`install.sh:30,97`: `INSTALL_DIR=$HERMES_HOME/hermes-agent`).
     Every later command runs with `HERMES_HOME=/tmp/hermes`, a fresh home: bundled skills are copied into
     `/tmp/hermes/skills/` and `SOUL.md` is seeded there on first start (`tools/skills_sync.py:396`,
     `hermes_cli/config.py:527-552`), not by the installer.
   - `DEFAULT_SETUP_TIMEOUT_SEC = 1200` (`:271`): the install takes 6-10 minutes per container.
3. `get_version_command`: `export PATH="$HOME/.local/bin:$PATH"; hermes version` (`:283-284`).

## 2. Model connection (`resolve_model_connection_config`, `hermes.py:157-243`; `run`, `:641-665`)

Harbor maps its `-m <provider>/<model>` and the auth flags to a Hermes `--provider` flag and environment.

| Harbor invocation | Hermes `--provider` | config `model`/`provider` | env | Hermes runtime (resolved by the tag's code, `scripts-main/route.py`) |
|---|---|---|---|---|
| `-m openai/<m> --base-url <url> --api-key-name <VAR>` (pi's run-1 style) | `openai-api` | `model: <m>`, `provider: auto` | `OPENAI_API_KEY`, `OPENAI_BASE_URL=<url>` | **provider `openai-api`, `api_mode: codex_responses`**: the OpenAI **Responses** API, `POST <url>/responses` |
| same plus `--api-format openai_chat_completions` | `custom:runtime` | `custom_providers: [{name: runtime, model: <m>, base_url: <url>, key_env: OPENAI_API_KEY, api_mode: chat_completions}]`, `provider: custom:runtime`, `model: <m>` | `OPENAI_API_KEY` (and `OPENAI_BASE_URL`) | **provider `custom`, `api_mode: chat_completions`**, `POST <url>/chat/completions` |
| board (HFHermes, 0.22.1) | `custom` | `model: {default, provider: custom, base_url, api_mode: chat_completions, supports_vision: true, api_key: ${OPENAI_API_KEY}}` | `OPENAI_API_KEY`, `OPENAI_BASE_URL` | provider `custom`, chat_completions |

Why `openai-api` means Responses: Harbor's `_NATIVE_PROVIDERS["openai"] = ("openai-api", ["OPENAI_API_KEY"])`
(`hermes.py:46-53`); Hermes declares `openai-api` with `transport="codex_responses"`
(`hermes_cli/providers.py:34-35`), and `_fallback_api_mode` → `determine_api_mode` returns that transport for any
non-OpenAI host (`hermes_cli/runtime_provider.py:181-199`, `hermes_cli/providers.py:462-482`). Harbor's comment
("direct OpenAI API … honouring OPENAI_BASE_URL") is right about the URL but not about the wire. A bare
`--provider openai` would instead expand to `custom` + `OPENAI_BASE_URL` + chat_completions
(`hermes_cli/runtime_provider_custom.py:638-655`), but Harbor never emits it.

**For Mouseion's recording run 1 (Chat Completions, like pi): pass `--api-format openai_chat_completions`.** The
`--api-format` flag exists on `harbor run` and `harbor trials start` (`cli/jobs.py:658-661`, `cli/trials.py:219-226`);
the value is the enum `openai_chat_completions` (`models/model_api_format.py`). With it, `model_api_format` is set, so
`_build_config_yaml` writes the `custom_providers` profile (`hermes.py:344-376`) and `run` sets
`hermes_provider_flag = "custom:runtime"` (`:663-664`). The system prompt then says `Provider: custom`, as on the
board. An empty API key becomes `api_key: no-key-required` in the profile (`:370-373`).

## 3. Config file (`_build_config_yaml`, `hermes.py:308-376`)

Written to `/tmp/hermes/config.yaml` with a heredoc before every run (`:669-679`), so it **overwrites** whatever is
there. `yaml.dump(..., default_flow_style=False)` sorts keys. For the `--api-format openai_chat_completions` case:

```yaml
checkpoints:
  enabled: false
custom_providers:
- api_mode: chat_completions
  base_url: http://192.0.2.1:8788/r/<trial>/v1
  key_env: OPENAI_API_KEY
  model: kit.glm-5.3-flash
  name: runtime
delegation:
  max_iterations: 50
memory:
  memory_enabled: false
  user_profile_enabled: false
model: kit.glm-5.3-flash
provider: custom:runtime
terminal:
  backend: local
  timeout: 180
toolsets:
- hermes-cli
```

What these keys do in 0.22.6:

- `toolsets: [hermes-cli]` at top level is **not read** by the gateway's tool selection: it uses
  `platform_toolsets.cli` or the platform default (`hermes_cli/tools_config.py:571-581`), which for `cli` resolves to
  the same core bundle. The rendered tool list is in `tools-0.22.6.json`.
- `memory.*: false` removes the `memory` tool (its check_fn fails) and the memory blocks; see `memory.md`.
- `terminal.timeout: 180` is the default command timeout (`tool-results.md`).
- `checkpoints.enabled: false`, `delegation.max_iterations: 50` (subagent turn cap).
- No `agent.max_turns` unless Harbor's `max_turns` option is set (`:326-327`); the gateway's default is 500
  (`tui_gateway/agent_callbacks.py:338-346`, `agent_factory.py:659`).
- Nothing sets `agent.reasoning_effort`, a context length, `max_tokens`, or `auxiliary.*`.

Harbor appends MCP servers to the same file if any are configured (`:382-396`, `cat >> /tmp/hermes/config.yaml`) and
copies task skills with `cp -r <skills_dir>/* /tmp/hermes/skills/` (`:402-410`); neither applies to plain
Terminal-Bench runs.

## 4. Command line and environment (`run`, `hermes.py:628-760`)

Environment for every agent command: `access.env` (the key and base-URL variables above) plus
`HERMES_HOME=/tmp/hermes`, `TERMINAL_ENV=local`, `HERMES_INSTRUCTION=<task text>` (`:644-648, 667`). The task text
goes through Harbor's optional prompt template (`with_prompt_template`, `base.py:186-205`; none in a plain run).

```bash
export PATH="$HOME/.local/bin:$PATH" && hermes --yolo chat -q "$HERMES_INSTRUCTION" -Q \
  --model kit.glm-5.3-flash --provider custom:runtime 2>&1 | stdbuf -oL tee /logs/agent/hermes.txt
```

- `--yolo`: no approval prompts (sets `HERMES_YOLO_MODE=1` in the CLI process, `hermes_cli/main.py:1713`). The
  gateway daemon does not inherit that variable (`DAEMON_STRIPPED_ENV`); the launch flags travel as `session.create`
  policy (`hermes_cli/gateway_session_store.py:475-486`, `env_launch_flags`). How yolo reaches the gateway's approval
  gate was not traced; approvals do not change request bytes unless a command is refused.
- `-q … -Q`: quiet one-shot (`hermes_cli/cli_single_query.py:473-536`): the session source is `oneshot`, the agent
  surface `cli` (`gateway/session_policy.py:85`).
- `--toolsets <list>` only if Harbor's `toolsets` option is set (`:724-725`); `--resume` only for Harbor's resume
  feature.
- **No `--reasoning`.** The request then carries `reasoning_effort: "medium"`, the custom profile's default for an
  unset effort (`plugins/model-providers/custom/__init__.py:46-54`, `agent/reasoning_params.py:50-85`). Mouseion's plan
  (thinking `high`) needs a wrapper that adds `--reasoning high` to the command or `agent.reasoning_effort: high` to
  the config. The board's HFHermes passed `--reasoning low`.
- The process is a thin client: it starts (or attaches to) a Hermes **gateway daemon** for `HERMES_HOME` and the turn
  runs there (`hermes_cli/cli_agent_setup_mixin.py:646-761`, `hermes_cli/gateway_client.py:320-375`,
  `hermes_cli/gateway_runtime_start.py:43-60`). The daemon is spawned with a stripped environment
  (`DAEMON_STRIPPED_ENV`, `gateway_runtime_start.py:19-41`: no `HERMES_INTERACTIVE`, `HERMES_SINGLE_QUERY_SESSION`,
  `TERMINAL_CWD`, `HERMES_YOLO_MODE`, …) and sets `HERMES_GATEWAY_SESSION=1`, `HERMES_EXEC_ASK=1`,
  `HERMES_INTERACTIVE=1` on `session.create` (`tui_gateway/server.py:961-963`). It exits after 600 s idle, so it can
  outlive the CLI (see `side-calls.md`).

After the run (in a `finally`), Harbor exports the session (`:736-760`):

```bash
export PATH="$HOME/.local/bin:$PATH" && (hermes sessions export /logs/agent/hermes-session.jsonl --source oneshot 2>/dev/null; \
  [ -s /logs/agent/hermes-session.jsonl ] || hermes sessions export /logs/agent/hermes-session.jsonl --source cli 2>/dev/null) \
  && head -n 1 /logs/agent/hermes-session.jsonl || true
```

with `HERMES_HOME=/tmp/hermes` only. This is a separate Hermes process after the agent run; it can make its own
requests (`side-calls.md`). The export's `messages` and `system_prompt` become `trajectory.json` (ATIF v1.2) via
`_convert_hermes_session_to_atif` (`:415-556`); token totals come from per-message `usage` if present.

## 5. What a Mouseion wrapper needs (proposal, the user's to decide)

Like `harbor_ext/mouseion_pi.py` for pi, a subclass of `harbor.agents.installed.hermes.Hermes`:

1. Base URL per trial (`http://192.0.2.1:8788/r/<trial>/v1`) and `--api-format openai_chat_completions`.
2. `--reasoning high` (or the config key), so the effort matches pi's run 1.
3. Optional, to control side calls: `auxiliary.title_generation.model_upgrade_enabled: false` to suppress the title
   call (`agent/title_generator.py:170-178`), or leave it on and record it (the user's decision is that it is part of
   the wire).
4. Optional, to pin the window (compaction run): `custom_providers[0].models.<m>.context_length` or a proxy that
   answers `/models` with `context_length` (`compaction.md`).
5. Save `/tmp/hermes/state.db`, `sessions/`, `memories/`, `skills/` and the gateway log after the export (for replay
   and for the memory phase; `memory.md`).
6. The recording proxy currently refuses (404, unrecorded) every path outside `/r/<id>/v1/...`
   (`proxy/recorder.py:86-97`), but Hermes probes `/r/<id>/api/tags`, `/r/<id>/props`, `/r/<id>/version`,
   `/r/<id>/api/v1/models` and `POST /r/<id>/api/show` (`side-calls.md`). For a wire-identity verdict the recorder
   should at least log those requests (and its 404 answers, which Hermes caches).

## 6. Differences from the board's adapter (0.22.1 trials)

| | Harbor 0.27.0 `Hermes` | board `HFHermes` |
|---|---|---|
| install | `install.sh --skip-setup --branch v…`, `hermes version` | same plus `hermes pm repair`, `hermes --version` |
| provider | `openai-api` (Responses) or `custom:runtime` with `--api-format` | `custom` with `model.base_url` |
| config | `model: <m>` string; no `supports_vision` | `model: {…, supports_vision: true}` |
| reasoning | none (→ medium) | `--reasoning low/high` (the run's effort) |
| export | `--source oneshot`, fallback `--source cli` | no `--source` |

`supports_vision: true` matters for bytes: with it the main model counts as vision-capable, which changes the
`browser_exec` description header and the image paths (`tools-0.22.6.json` was rendered without it, as Harbor writes
the config).
