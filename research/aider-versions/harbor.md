# Harbor 0.27.0: how it installs and runs Aider 0.86.2

Source: `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/aider.py` (206 lines), with
`agents/installed/base.py`, `llms/litellm_config.py`, `agents/agent_auth_resolution.py`. §1–§3 were captured by
building the adapter through Harbor's own `AgentFactory.create_agent_from_config` (`-m openai/kit.glm-5.3-flash
--base-url http://192.0.2.1:8788/r/TRIAL/v1 --api-key-name MOUSEION_PROXY_KEY --api-format
openai_chat_completions --ak reasoning_effort=high`) and running `install` and `run` against a stand-in environment
that records each `exec` and runs nothing (`drivers/harbor_capture.py`).

## 1. Install (`Aider.install`)

1. `ensure_system_dependencies(curl, git, coreutils)` as root (`command -v` checks).
2. As the agent user:

   ```bash
   set -euo pipefail; curl -LsSf https://aider.chat/install.sh | sh && if [ -f "$HOME/.local/bin/env" ]; then source "$HOME/.local/bin/env"; fi && aider --version
   ```

   `https://aider.chat/install.sh` (fetched 2026-11-26, 57,501 bytes, sha256
   `0c907752bf2a087fecbc0fe9f2dce7f6a6e46f379dfb8e41acf99b6b810b8567`) is Astral's uv installer pinned to **uv 0.5.9**,
   which then runs `uv tool install --force --python python3.12 --with pip aider-chat@latest`.
   - **Aider's version is not pinned**: `--ak version=…` is ignored by this adapter (no `version` in its install);
     `@latest` is 0.86.2 today.
   - Aider's own dependencies are exact pins (`README.md`): litellm 1.81.10, openai 2.20.0, … The interpreter is
     uv's newest CPython 3.12 (3.12.13 here).
3. Version: `. $HOME/.local/bin/env; aider --version`.

## 2. Model connection

- `litellm_model_name` → `openai/kit.glm-5.3-flash`.
- Environment of the run: `OPENAI_BASE_URL=<url>`, `OPENAI_API_KEY=<key>`, and `AIDER_API_KEY_SETTINGS` = the JSON
  `[{"name": "aider/extra_params", "extra_params": {"api_key": "<key>", "api_base": "<url>"}}]`.
- The launch shell writes `AIDER_API_KEY_SETTINGS` into a `mktemp` file and passes it as
  `--model-settings-file="$settings_path"` (removed on exit). Aider merges `aider/extra_params` into every model's
  `extra_params`, so `api_key` and `api_base` become `litellm.completion` arguments: **the base URL reaches LiteLLM
  this way**, not through `OPENAI_BASE_URL` (unused once `api_base` is given) or `--openai-api-base`.
- `--api-format` is accepted as `openai_chat_completions` or `anthropic_messages`; Responses is not supported.

## 3. The command (captured)

```bash
(set -o pipefail) 2>/dev/null && set -o pipefail; . $HOME/.local/bin/env;
settings_path=$(mktemp /tmp/aider-model-settings.XXXXXX) || exit $?; trap 'rm -f "$settings_path"' EXIT;
printf '%s' "$AIDER_API_KEY_SETTINGS" > "$settings_path" || exit $?;
if command -v git >/dev/null 2>&1 && ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  { git init -q && timeout 120 git add -A && git -c user.name=Agent -c user.email=agent@localhost commit -q --no-verify --allow-empty -m 'Task files before agent run'; }
  || echo 'agent: could not snapshot the workspace for aider' >&2; fi;
aider --yes --chat-history-file=/logs/agent/aider.chat.history.md --reasoning-effort high
  --model-settings-file="$settings_path" --model=openai/kit.glm-5.3-flash --message='<task, shell-quoted>'
  2>&1 | stdbuf -oL tee /logs/agent/aider.txt
```

(one line). Notes:

- `--yes` is argparse's abbreviation of `--yes-always` (the only option starting with `--yes`): every confirmation is
  answered yes except shell commands (`side-calls.md` §4).
- The git snapshot makes `/app` a repo whose files are all tracked (so they are in the repo map); when `/app` is
  already inside a repo nothing is committed, and uncommitted changes there lead to dirty commits.
- Options the adapter can add (`AiderOptions`): `--reasoning-effort`, `--thinking-tokens`, `--cache-prompts`,
  `--auto-lint`, `--auto-test`, `--test-cmd`, `--stream`, `--map-tokens`. `--restore-chat-history` on resume.
- No `--no-analytics`, `--no-check-update`, `--no-detect-urls`, `--no-auto-commits`, `--no-gitignore`,
  `--no-show-model-warnings`, `--no-check-model-accepts-settings`, `--edit-format`, `--timeout`, `--no-pretty`
  (Aider detects the dumb, non-tty output itself and turns pretty output off).
- stdin is not redirected (Harbor's exec gives no tty; `--message` never reads it).
- `populate_context_post_run` does nothing: no token counts or trajectory for Harbor.

## 4. Run shape

One process, one user turn: the task, up to 3 reflections, a commit-message request after each applied edit, and
summary requests in a thread that the process waits for (`side-calls.md`, `compaction.md`). The command ends when
Aider exits; **no request follows the exit**, so no `POST_EXIT_WAIT` is needed.

## 5. What Mouseion's wrapper must change, and why

| Change | Why | Options / recommendation |
|---|---|---|
| `__TRIAL__` in the base URL → trial name | one recording per trial; the URL is in `OPENAI_BASE_URL` and inside the `AIDER_API_KEY_SETTINGS` JSON (both handled by `MouseionAgent.exec_as_agent`, which rewrites `env` values) | — |
| **Pin Aider**: replace `curl … install.sh \| sh` with uv + `uv tool install --force --python python3.12 --with pip aider-chat==0.86.2` | the adapter installs `@latest`; the static check is against 0.86.2 | recommended; keep the installer's uv 0.5.9 or the current uv (uv's version does not change Aider's pinned resolution) |
| **Reasoning effort**: add `--no-check-model-accepts-settings` (Harbor already adds `--reasoning-effort high` from `--ak reasoning_effort=high`) | otherwise Aider drops the effort for an unknown model | the user's call (`README.md`, For the user 2); recommended: add it |
| `--no-analytics` | 10% of trials would opt in to PostHog under `--yes` | the user's call (For the user 3); recommended |
| `HOME_DIRS = ('"$HOME/.aider"', '/app/.aider.input.history')` | analytics state, the cached price map, installs; the chat history is already in `/logs/agent` | — |
| `INSTALL_RECORD`: `uv --version; uv tool list --show-with --show-version-specifiers; uv pip freeze --python "$(uv tool dir)/aider-chat/bin/python"; aider --version; uname -a` | the exact resolution of the trial | — |
| `RUN_MARK = "aider --yes"`; no `POST_EXIT_WAIT` | the process exits only after its last request (§4) | — |
| (not changed) `--no-detect-urls`, `--no-gitignore`, `--no-auto-commits` | they change what the model sees or what the harness does | keep as shipped (For the user 4, 5) |

The recording proxy records only paths under `/r/<trial>/v1/…`: Aider sends nothing else to the endpoint, so a
complete wire is the chat-completions requests (main, commit, summary).
