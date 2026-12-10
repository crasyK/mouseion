# Harbor 0.27.0: how it installs and runs mini-swe-agent 2.4.6

Source: `harbor==0.27.0` from PyPI (Apache-2.0), adapter `harbor/agents/installed/mini_swe_agent.py`, with
`agents/installed/base.py`, `llms/litellm_config.py`, `agents/agent_auth_resolution.py`, `cli/jobs.py`,
`agents/factory.py`, `trial/trial.py`. §4's commands were captured by building the adapter through Harbor's own
`AgentFactory` and running `install` and `run` against a stand-in environment that records each `exec` and runs
nothing (no container, no model).

## 1. Install (`MiniSweAgent.install`)

1. `ensure_system_dependencies(curl, bash, build_tools, git)` as root: `command -v` checks, packages only if missing.
2. As the agent user, one command:

   ```bash
   set -euo pipefail; if ! command -v uv …; then curl -LsSf https://astral.sh/uv/install.sh | sh; fi && … &&
   export PATH="$HOME/.local/bin:$PATH" && uv python install 3.12 &&
   uv tool install --python 3.12 mini-swe-agent==2.4.6 --with 'litellm[mcp]' --with orjson --with fastapi &&
   mini-swe-agent --help
   ```

   - `==2.4.6` is Harbor's `version` agent kwarg (`--ak version=2.4.6`).
   - **Nothing else is pinned:** uv (the newest, from astral.sh), CPython 3.12's newest patch, LiteLLM and the OpenAI
     SDK (resolved at install time). LiteLLM decides whether `reasoning_effort` survives and how the assistant
     history is re-sent; the OpenAI SDK writes headers and the body (`request-assembly.md`). The board's own adapter
     pinned `litellm==1.103.5`; Harbor 0.27.0's comment says LiteLLM 1.106.x.
3. Version: `uv tool list | grep mini-swe-agent`.

## 2. Model connection (`resolve_model_connection_config`, `run`)

With `-m openai/kit.glm-5.3-flash --base-url <url> --api-key-name MOUSEION_PROXY_KEY --api-format
openai_chat_completions`:

- `litellm_model_name` → `openai/kit.glm-5.3-flash` (transport `openai` for Chat Completions).
- The key goes into the environment twice: `OPENAI_API_KEY` and `MINI_SWE_AGENT_MODEL_API_KEY_JSON` (the key as a
  JSON string, expanded by the shell into `-c "model.model_kwargs.api_key=$MINI_SWE_AGENT_MODEL_API_KEY_JSON"`, so it
  isn't in the logged command).
- The URL: `OPENAI_BASE_URL=<url>` and `-c model.model_kwargs.api_base=<url>` (LiteLLM uses the latter).
- `-c model.model_kwargs.custom_llm_provider=openai`, `-c model.model_class=litellm` (because `--api-format` is set).
- Without `--api-format`, Harbor would leave the model class to mini (LiteLLM, the same) and only forward the
  provider's environment; the `--api-format` route is the one checked.

## 3. Options and config

- **Reasoning effort:** `--ak reasoning_effort=high` (or `harbor run --effort high`, which sets the same kwarg) →
  `-c model.model_kwargs.reasoning_effort=high` (top level, not `extra_body`, so LiteLLM maps it). Under mini.yaml's
  `drop_params: true`, LiteLLM 1.111.0 keeps it: an `openai/` model it doesn't know is configured as
  `OpenAIUnknownModelConfig`, "typically a LiteLLM proxy alias, so forward reasoning_effort and let the server decide"
  (`llms/openai/chat/gpt_transformation.py`). Checked offline: `"reasoning_effort":"high"` in every request. Older
  LiteLLM dropped it for unknown models, which is why the board passed a model registry (`litellm_model_registry`
  kwarg → `-c model.litellm_model_registry=…`, `supports_reasoning: true`).
- `max_tokens` (`--ak max_tokens=N`) → `max_completion_tokens` for `openai/` with an effort, else `max_tokens`. Not
  set: no length limit is sent (as in Hermes's run and the board's mini trials; pi's run set 16,384 its own way).
- `cost_limit` default `"0"` → `--cost-limit 0`: no cost limit.
- LiteLLM timeout 3,600 s (`-c model.model_kwargs.timeout=3600`; LiteLLM's own default is 600).
- `X-Session-ID: <trial>__agent` header on every request (`-c model.model_kwargs.extra_headers.X-Session-ID=…`;
  Harbor sets `session_id` per trial; `--ak session_id_headers=[…]` renames it).
- `-c mini` first: mini's `-c` replaces the default config instead of merging into it, so Harbor prepends the packaged
  `mini.yaml`. `get_config_path("mini")` tries `./mini.yaml` (the task's working directory!), `$MSWEA_CONFIG_DIR`, then
  the package: a task with its own `mini.yaml` in its working directory would replace mini's prompt (none of the 10
  run-1 tasks is known to; not checked).
- No `config`/`config_file` (no custom YAML is written), no registry, no MCP servers (an MCP server would append a
  paragraph to the task).
- Environment for the run: the connection's (`OPENAI_API_KEY`, `OPENAI_BASE_URL`) plus `MSWEA_CONFIGURED=true` (no
  first-run setup prompt) and `MSWEA_COST_TRACKING=ignore_errors` (an unknown model's cost is 0 instead of an error).

## 4. The command (captured)

```bash
if [ -f "$HOME/.local/bin/env" ]; then . "$HOME/.local/bin/env"; else export PATH="$HOME/.local/bin:$PATH"; fi;
mini-swe-agent --yolo --model=openai/kit.glm-5.3-flash --task='<task, shell-quoted>'
  --output=/logs/agent/mini-swe-agent.trajectory.json --cost-limit 0 -c mini -c model.model_kwargs.timeout=3600
  -c model.model_kwargs.extra_headers.X-Session-ID=<trial>__agent -c model.model_kwargs.reasoning_effort=high
  -c "model.model_kwargs.api_key=$MINI_SWE_AGENT_MODEL_API_KEY_JSON" -c model.model_kwargs.custom_llm_provider=openai
  -c model.model_class=litellm -c model.model_kwargs.api_base=http://192.0.2.1:8788/r/<trial>/v1
  --exit-immediately 2>&1 </dev/null | tee /logs/agent/mini-swe-agent.txt
```

(one line; Harbor prefixes `(set -o pipefail) 2>/dev/null && set -o pipefail;`). mini then runs `InteractiveAgent`
(`mini.py`'s default) in `yolo` mode with `confirm_exit: false`, `LocalEnvironment` in the task's working directory,
and writes its trajectory after every step. After the run Harbor converts the trajectory to ATIF on the host
(`populate_context_post_run`); nothing goes to the endpoint.

## 5. Mouseion's wrapper (`runs/2026-11-26-mini-swe-agent-rec1/mouseion_mini.py`)

`MouseionMini(MouseionAgent, MiniSweAgent)`, captured through Harbor the same way:

1. `__TRIAL__` → trial name in `api_base` (command) and `OPENAI_BASE_URL` (environment): the mixin.
2. `uv tool install --exclude-newer 2026-11-25T23:00:00Z …`: the static check's resolution (litellm 1.111.0, openai
   3.59.0). Without it LiteLLM would be whatever PyPI has at 07:00, and LiteLLM releases almost daily. Turned off
   with `MOUSEION_EXCLUDE_NEWER=` (NOTES.md, "For the user").
3. `INSTALL_RECORD`: uv's version, `uv tool list --show-with --show-version-specifiers`, the tool venv's full
   `uv pip freeze`, `uname -a` → `/logs/agent/install.txt`.
4. `HOME_DIRS`: `$HOME/.config/mini-swe-agent` → `/logs/agent/home.tgz`.
5. No `POST_EXIT_WAIT`: nothing is sent after the last reply.

Effort is set with Harbor's own `--ak reasoning_effort=high`; the adapter can be pointed at the proxy as shipped. No
change to the adapter's command is needed beyond the install pin.
