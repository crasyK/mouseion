# Harbor 0.27.0: how it installs and runs OpenHands

Source: `harbor==0.27.0` (Apache-2.0): `harbor/agents/installed/openhands_sdk.py` (417 lines),
`openhands_sdk_runner.py` (490 lines), `openhands.py` (1,075 lines), with `llms/litellm_config.py` and
`agents/agent_auth_resolution.py`. §2 and §3 were captured by building each adapter through
`AgentFactory.create_agent_from_config` (`-m openai/kit.glm-5.3-flash --base-url http://192.0.2.1:8788/r/TRIAL/v1
--api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions --ak reasoning_effort=high --ak version=1.64.1`)
and running `install`, `configure` and `run` against a stand-in environment that records each `exec` and runs nothing
(`drivers/harbor_capture.py`).

## 1. The two adapters

| | `openhands-sdk` (followed here) | `openhands` (legacy) |
|---|---|---|
| Installs | `uv pip install openhands-sdk==<v> openhands-tools==<v> fastapi` into `/opt/openhands-sdk-venv`, Python 3.12 (`python_version`) | `uv pip install openhands-ai[==<v>]` (or `git+https://github.com/All-Hands-AI/OpenHands.git@<git_version>`) into `/opt/openhands-venv`, Python 3.13, `SKIP_VSCODE_BUILD=true` |
| Runs | Harbor's `run_agent.py` (the SDK runner, uploaded to `/installed-agent/`) | `python -m openhands.core.main --task=…` with `RUNTIME=local`, `SANDBOX_VOLUMES=${PWD}:/workspace:rw` |
| Agent | SDK `Agent` (terminal, file_editor, task_tracker, finish) | V0 `CodeActAgent` |
| Today | works with 1.64.1 | `openhands-ai` 1.11.0 (latest on PyPI) has no `openhands.core.main`; the install's own check fails. Needs an old V0 pin. |
| Options | `load_skills`, `skill_paths`, `collect_token_ids`, `max_iterations`, `temperature`, `config` (native `LLM` settings), `python_version`, `reasoning_effort` | env options: `LLM_NATIVE_TOOL_CALLING`, `LLM_REASONING_EFFORT`, `LLM_TEMPERATURE`, `MAX_ITERATIONS`, `LLM_CACHING_PROMPT`, `LLM_TOP_P`, `LLM_NUM_RETRIES`, `MAX_BUDGET_PER_TASK`, `LLM_DROP_PARAMS`, `LLM_DISABLE_VISION`, `model_info`, `api_base` |

## 2. Install (`OpenHandsSDK.install`, `configure`)

1. If `/opt/openhands-sdk-venv/bin/python -c "import openhands.sdk"` already works (a pre-baked image), skip.
2. `ensure_system_dependencies(curl, coreutils)` (no tmux, no git).
3. As root: `mkdir -p /opt/openhands-sdk-venv && chown <agent>:<agent> /opt/openhands-sdk-venv`.
4. As the agent:

   ```bash
   set -euo pipefail; curl -LsSf https://astral.sh/uv/install.sh | sh && if [ -f "$HOME/.local/bin/env" ]; then source "$HOME/.local/bin/env"; fi && uv python install 3.12 && uv venv /opt/openhands-sdk-venv --python 3.12 --clear && source /opt/openhands-sdk-venv/bin/activate && uv pip install openhands-sdk==1.64.1 openhands-tools==1.64.1 fastapi
   ```

   Without `--ak version` the packages are unpinned (latest). Dependencies float within the SDK's ranges: litellm
   `>=1.108.3,<1.109` (1.108.18 on 2026-11-26), openai unpinned (2.54.0), fastapi unpinned.
5. `configure`: uploads Harbor's `openhands_sdk_runner.py` as `/installed-agent/run_agent.py` (`chmod +x`).
6. Version: `/opt/openhands-sdk-venv/bin/python -c 'import openhands.sdk; print(openhands.sdk.__version__)'`.

## 3. The command and environment (captured)

The instruction is written to `/installed-agent/instruction.txt` (owned by the agent; argv is capped at 128 KiB), then:

```bash
(set -o pipefail) 2>/dev/null && set -o pipefail; /opt/openhands-sdk-venv/bin/python /installed-agent/run_agent.py \
    --instruction-file=/installed-agent/instruction.txt --logs-dir="$AGENT_LOGS_DIR" \
    --trajectory-path="$TRAJECTORY_PATH" 2>&1 | stdbuf -oL tee /logs/agent/openhands_sdk.txt
```

Environment:

| Variable | Value |
|---|---|
| `LLM_API_KEY` | the key |
| `LLM_BASE_URL` | `http://192.0.2.1:8788/r/TRIAL/v1` (`litellm_api_base`; `/v1` kept) |
| `LLM_MODEL` | `openai/kit.glm-5.3-flash` |
| `LLM_REASONING_EFFORT` | `high` (from `--ak reasoning_effort=high`; dropped by the SDK for this model, `request-assembly.md` §4) |
| `LLM_CONFIG` | `{"api_mode": "chat"}` (from `--api-format openai_chat_completions`) plus any `--ak config=…` fields (connection fields are refused) |
| `AGENT_LOGS_DIR`, `TRAJECTORY_PATH` | `/logs/agent`, `/logs/agent/trajectory.json` |
| `LOAD_SKILLS`, `SKILL_PATHS` | `1`, the eight user skill directories (`prompt-assembly.md` §4) |
| (optional) `MCP_SERVERS_JSON`, `MAX_ITERATIONS`, `LLM_TEMPERATURE`, `LITELLM_EXTRA_BODY` | not set here |

No session header option: unlike mini-swe-agent's adapter, this one sends no `X-Session-ID`; the SDK sends its own
`x-litellm-session-id` (the conversation UUID).

## 4. What the runner builds (and how it differs from OpenHands's default agent)

`build_llm()` → `LLM(api_mode="chat", reasoning_effort=…, model=…, base_url=…, api_key=…)`;
`Agent(llm, tools=[terminal, file_editor, task_tracker], agent_context=AgentContext(skills))`;
`Conversation(agent, workspace=os.getcwd())` (the task's working directory, `/app` in Terminal-Bench);
`send_message(instruction)`; `run()`; then it writes an ATIF trajectory (system prompt, tool definitions, events,
token counts) to `/logs/agent/trajectory.json`, which `populate_context_post_run` reads for Harbor's metrics.

Compared with `get_default_agent(llm, cli_mode=True)` (OpenHands's own preset, used by the CLI and agent server):

| | Harbor runner | OpenHands default |
|---|---|---|
| condenser | **none** | `LLMSummarizingCondenser(max_size=80, keep_first=4)` |
| `system_prompt_kwargs` | none (the risk section defaults to CLI wording anyway) | `{"cli_mode": true}` |
| tools | terminal, file_editor, task_tracker (+ finish) | the same in CLI mode (browser tools off) |
| skills | user directories only, always-on | also project skills (`AGENTS.md`, `.openhands/…`) through the agent server's loaders (not checked in detail) |
| persistence | in memory | conversation directory on disk (CLI, agent server) |

## 5. What Mouseion's wrapper must change, and why

| Change | Why | Options / recommendation |
|---|---|---|
| `__TRIAL__` in the base URL → trial name | the URL is only in `LLM_BASE_URL` (env), handled by `MouseionAgent.exec_as_agent` | — |
| `--ak version=1.64.1` | pins the SDK and tools | recommended |
| **Freeze the resolution:** add `--exclude-newer 2026-11-26T00:00:00Z` to the `uv pip install` | litellm floats within 1.108.x (a patch release could change key order or features), openai and fastapi float | recommended, as mini-swe-agent's wrapper does |
| **Reasoning effort:** `--ak config='{"capability_overrides": {"supports_reasoning_effort": true}}'` with `--ak reasoning_effort=high` | the SDK drops the effort for an unknown model | the user's call (README, For the user 4); recommended |
| `HOME_DIRS = ('"$HOME/.openhands"',)` | profiles lock, a `SOUL.md` if any; the trajectory is already in `/logs/agent` | — |
| `INSTALL_RECORD`: `uv --version; /opt/openhands-sdk-venv/bin/python -c 'import openhands.sdk, openhands.tools; …'; uv pip freeze --python /opt/openhands-sdk-venv/bin/python; command -v tmux; uname -a` | the resolution, and whether tmux was there (it decides the terminal backend and its output bytes) | — |
| `RUN_MARK = "/installed-agent/run_agent.py"`; no `POST_EXIT_WAIT` | the runner makes no request after `conversation.run()` returns | — |
| (not changed) condenser, skills, `cli_mode` | they are Harbor's configuration of the harness | keep (README, For the user 3) |

The recording proxy records only `/r/<trial>/v1/…`: the SDK sends nothing else to the endpoint, so the main
requests are the complete wire.
