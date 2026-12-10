# Harbor 0.27.0: how it installs and runs SWE-agent

Source: `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/swe_agent.py` (799 lines), with
`agents/installed/base.py`, `llms/litellm_config.py`, `agents/agent_auth_resolution.py`. §2–3 were captured by building
the adapter with Harbor's `AgentFactory` (`-m openai/kit.glm-5.3-flash --base-url …/r/__TRIAL__/v1 --api-key-name
MOUSEION_PROXY_KEY --api-format openai_chat_completions --ak reasoning_effort=high`) and running `install` and `run`
against a fake environment that records each `exec` (`drivers/harbor_cmd.py`). The adapter's docstring: SWE-agent
"only supports running as root" (setup refuses another default user), the repository is `/testbed` if it exists, else
the task's working directory, "used in place as a `preexisting` repo. It must be a committed Git checkout".

## 1. Install (as root)

1. `ensure_system_dependencies(curl, build_tools, git, tmux, coreutils)`: `command -v` checks, packages only if missing.
2. uv from astral.sh if missing.
3. One command: `uv python install 3.12 && uv venv /opt/sweagent-venv --python 3.12 && source …/activate && rm -rf
   /opt/sweagent-repo && <clone> && uv pip install /opt/sweagent-repo 'litellm[mcp]'`, then copies the repository's
   `config/` and `tools/` into site-packages (SWE-agent finds them next to its package), and `config/default.yaml` to
   `/opt/sweagent-configs/default.yaml`.
   - `<clone>` without a version: `git clone --depth 1 https://github.com/SWE-agent/SWE-agent.git /opt/sweagent-repo`,
     **main's head at install time**. With `--ak version=X`: `git init`, then `git fetch --depth 1 origin --
     refs/heads/X || … refs/tags/X || … X`, `git checkout --detach FETCH_HEAD`: a branch, a tag (`v1.1.0`) or a full
     commit SHA.
   - Nothing else is pinned (README, "Dependencies").
4. `/usr/local/bin/sweagent`: `source /opt/sweagent-venv/bin/activate; exec python -m sweagent.run.run "$@"`; a
   `testbed-conda.sh` profile snippet appended to `/root/.bashrc` (activates a SWE-bench `testbed` conda env if the
   image has one).
5. Version check `/opt/sweagent-venv/bin/pip show swe-agent`: fails (a uv venv has no pip; the distribution is named
   `sweagent`), so Harbor records no version. Cosmetic.

## 2. The run command (captured)

```bash
set -euo pipefail
set +u
. /etc/profile.d/testbed-conda.sh || true
set -u
cp /opt/sweagent-configs/default.yaml /opt/sweagent-configs/runtime-effective.yaml
/opt/sweagent-venv/bin/python - /opt/sweagent-configs/runtime-effective.yaml high 0 1 1 <<'PY'
…   # pops api_key/api_base from the YAML model; sets model.top_p = None, model.temperature = 1; yaml.safe_dump
PY
mkdir -p /logs/agent
cat > '/logs/agent/problem_statement.md' << 'SWE_AGENT_INSTRUCTION_<uuid hex>'
<instruction>
SWE_AGENT_INSTRUCTION_<uuid hex>
sweagent run --agent.model.name=openai/kit.glm-5.3-flash --problem_statement.path=/logs/agent/problem_statement.md
  --env.deployment.type=local --output_dir=/logs/agent/swe-agent-output --env.repo.type=preexisting
  "--env.repo.repo_name=$(if [ -d /testbed ]; then echo /testbed; else pwd; fi)"
  --config=/opt/sweagent-configs/runtime-effective.yaml
  --agent.model.completion_kwargs '{"custom_llm_provider": "openai", "reasoning_effort": "high"}'
  --agent.model.api_key="$SWE_AGENT_MODEL_API_KEY" --agent.model.api_base=http://192.0.2.1:8788/r/<trial>/v1
  2>&1 | stdbuf -oL tee /logs/agent/swe-agent.txt
```

(the `sweagent run` part is one line). Environment: `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `SWE_AGENT_MODEL_API_KEY`
(all the proxy key/URL). After the run Harbor copies the `.traj` file to `/logs/agent/swe-agent.trajectory.json` and
converts it to ATIF on the host.

- **Effort:** `--ak reasoning_effort=high` → `completion_kwargs.reasoning_effort` on the command line (the dict
  replaces the YAML's `completion_kwargs`; default.yaml has none). Because the model is `openai/…` with active
  reasoning, the patch script also sets `top_p: null` and `temperature: 1` ("LiteLLM rejects both defaults for OpenAI
  models with active reasoning"). Sent: `"temperature":1.0`, `"reasoning_effort":"high"`, no `top_p`.
- **Endpoint:** `api_base` → LiteLLM; `custom_llm_provider: openai` because `--api-format` is set. Works as is.
- **Model name** `openai/kit.glm-5.3-flash` → LiteLLM strips the prefix: `"model":"kit.glm-5.3-flash"`.
- **No timeout** is passed: LiteLLM's 600 s per attempt (`x-stainless-read-timeout: 600.0`; mini's Harbor run sets
  3,600).
- **No session header:** unlike mini's adapter, no `X-Session-ID` (the proxy's `/r/<trial>/` path carries the trial).
- The instruction gets a trailing newline from the heredoc; an MCP-servers paragraph would be appended to it (none).
- `--ak` options: `per_instance_cost_limit`, `total_cost_limit`, `max_input_tokens`, `temperature`, `top_p`,
  `completion_kwargs` (map to `--agent.model.*`); `SWEAGENT_CONFIG` (env) swaps the YAML.

## 3. What SWE-agent then does before the first request

`RunSingle.run`: `env.start()` (SWE-ReX `LocalDeployment` in-process, a bash session sourcing `/root/.bashrc`, exports
`LANG`/`LC_ALL=C.UTF-8`, `PIP_PROGRESS_BAR`, `PAGER`), **reset**: `cd /` then `cd //app && export ROOT=$(pwd -P) &&
git fetch && git status && git restore . && git reset --hard && git checkout HEAD && git clean -fdq` (raises on a
non-zero exit; note the double slash: `repo_name` is the absolute path, prefixed with `/`); then the agent: uploads the
three tool bundles to `/root/tools/<bundle>`, sources each `install.sh` (`edit_anthropic`'s runs `pip install
'tree-sitter==0.21.3'` and `tree-sitter-languages`, failures ignored), checks `which` for each tool, writes
`/root/.swe-agent-env` (the registry: `USE_FILEMAP`, `SUBMIT_REVIEW_MESSAGES`) and `/root/state.json`, runs
`_state_anthropic` (writes `{"working_dir": <cwd>}`), and renders the first messages.

## 4. Two blockers, and what Mouseion's wrapper must change

**(a) The run ends after the first reply.** `GenericAPIModelConfig.per_instance_cost_limit` defaults to 3.0; after each
reply `litellm.cost_calculator.completion_cost(response, model="openai/kit.glm-5.3-flash")` raises "This model isn't
mapped yet", which SWE-agent turns into `ModelConfigurationError` whenever a cost limit is set; the agent exits
(`exit_error`, then autosubmits). Harbor sets the limits to 0 only for `hosted_vllm/` models. Checked offline: the
`harbor-default` scenario makes **exactly one request**. Fix: `--ak per_instance_cost_limit=0` (Harbor's option;
`total_cost_limit` already defaults to 0). This changes nothing on the wire.

**(b) A task directory that isn't a git checkout fails before any request.** `git fetch` outside a repository exits 128,
the reset raises "Failed to clean repository", `sweagent run` exits; Harbor records an agent error with no model call.
(Inside a repository without a remote `git fetch` exits 0.) Most Terminal-Bench working directories are not git
checkouts; also `submit` (`git add -A && git diff --cached > /root/model.patch`, run from `$ROOT`) needs one, else the
model gets a Python traceback (`FileNotFoundError: /root/model.patch`). And where the directory *is* a checkout, the
reset discards uncommitted changes and untracked files the task may have set up (`git restore .`, `reset --hard`,
`clean -fdq`).

Options (the user's call, `NOTES.md` "For the user" when the entry is built):

1. **Recommended:** the wrapper prepends, in the run command, `if ! git -C "$D" rev-parse --is-inside-work-tree >/dev/null 2>&1; then git -C "$D"
   init -q && git -C "$D" add -A && git -C "$D" -c user.name=mouseion -c user.email=mouseion@localhost commit -qm
   base; fi` for the working directory, and adds `--env.repo.reset=False` so an existing checkout is left as the task
   built it. The model-facing layer stays exactly SWE-agent's (prompt, tools, review-then-submit with a real diff);
   the environment gains a `.git` where there was none.
2. Only `--env.repo.reset=False`: no `.git` added, but `submit` answers with a traceback, so the run can't end by
   submitting (only by `exit`, a cost/time limit or three format errors).
3. Only the `git init` prelude: SWE-agent's reset then runs as shipped, but wipes uncommitted state in tasks that come
   with a repository (`fix-git`).

**Other changes, as for the other wrappers:** pin the version (`--ak version=<sha or v1.1.0>`), freeze the dependency
resolution (`uv pip install --exclude-newer 2026-11-25T23:00:00Z …`, as mini's wrapper does, which needs the install
step overridden), keep the key out of the logged command (Harbor already passes it as `"$SWE_AGENT_MODEL_API_KEY"`).
The adapter can be pointed at the proxy and can set the effort as shipped.

## 5. Behaviour Harbor leaves at SWE-agent's defaults (worth knowing before a recording run)

- **30 s per command** (`tools.execution_timeout`), interrupted with a cancel message; **3 timeouts in a row end the
  run**; **1,800 s of command time in total** ends the run at the next step (`total_execution_timeout`). Long builds in
  Terminal-Bench tasks will hit these.
- The blocklist (main): any action starting with `vim`, `vi`, `emacs`, `nano`, `nohup`, `gdb`, `less`, `tail -f`,
  `python -m venv`, `make` is refused, and so is anything else that merely starts with those letters (`view…`,
  `makeinfo`, `lessc`); exact `python`, `python3`, `bash`, `sh`, `su`, … too; `radare2`/`r2` unless `-c`.
- The shell's `python3`/`python` is SWE-agent's venv (Python 3.12) unless the image's `.bashrc` changes `PATH`: the
  local deployment's bash inherits the activated venv's `PATH`.
- `pwd` in the model's shell prints `//app` (bash keeps the leading `//` of `cd //app`); the prompt says `/app`
  (`_state_anthropic` uses `os.getcwd()`).
- No step limit; the agent timeout (×3 in our runs) kills the process.
