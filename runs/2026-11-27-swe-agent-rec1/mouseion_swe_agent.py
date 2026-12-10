"""Mouseion's Harbor wrapper for SWE-agent main 3ea751c (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `SweAgent` adapter (`harbor/agents/installed/swe_agent.py`) as shipped, with `harbor_ext/
mouseion_base.py`'s shared behaviour and these changes (research/swe-agent-versions/harbor.md §4; the user's
decisions: plan-automation.md §4 decision 13, docs/overnight-2026-11-26.md item 32):

1. One recording id per trial (mixin): `__TRIAL__` in the base URL becomes the trial's folder name. The adapter puts
   the URL in the command line (`--agent.model.api_base=<url>`, what LiteLLM uses) and in `OPENAI_BASE_URL` (unused
   once `api_base` is given); the mixin's `exec_as_agent` rewrites both.
2. **SWE-agent pinned at main 3ea751c087f32b16e039a2233dd6eefecef325d5** (what Harbor installs today): the record
   script passes `--ak version=<that sha>`, and Harbor's clone falls through to `git fetch --depth 1 origin -- <sha>`.
   The wrapper refuses any other version (`1.1.0` without the `v` would fail all three fetches and the install).
3. **The dependency resolution is frozen** (`EXCLUDE_NEWER`, default 2026-11-25T23:00:00Z, as mini-swe-agent's run):
   Harbor's `uv pip install /opt/sweagent-repo 'litellm[mcp]'` pins nothing, and LiteLLM writes the request bytes
   (body key order, the re-sent assistant message, the OpenAI SDK's headers). The static check ran on the resolution
   of that moment (litellm 1.111.0, openai 3.59.0, httpx2 2.16.2, swe-rex 1.4.0). `MOUSEION_EXCLUDE_NEWER=` (empty)
   installs as Harbor ships instead.
4. **A git checkout where there is none** (the user's decision 13): before `sweagent run`, in the run command, the
   repository directory Harbor names (`/testbed` if it exists, else the working directory) gets `git init`, `git add
   -A` and one commit (author `mouseion <mouseion@localhost>`, `--allow-empty`) **only when it isn't inside a git
   work tree already**; `/logs/agent/mouseion-git.txt` says which happened. Without a checkout SWE-agent's reset runs
   `git fetch` and fails before the first request, and `submit` answers with a traceback.
5. **`--env.repo.reset=False`** (decision 13): SWE-agent leaves the checkout as the task built it (its reset would run
   `git fetch`, `git restore .`, `git reset --hard` and `git clean -fdq`, discarding a task's uncommitted state, as in
   fix-git).
6. **`per_instance_cost_limit=0`** (decision 13): LiteLLM can't price `openai/kit.glm-5.3-flash`, and SWE-agent's
   default $3 limit turns that into an error after the first reply. The record script passes
   `--ak per_instance_cost_limit=0` (Harbor's option, `--agent.model.per_instance_cost_limit=0`); the wrapper sets the
   same when it is missing. No wire change.
7. What was installed (mixin, `INSTALL_RECORD`): the exclude-newer date, SWE-agent's commit, the venv's full `uv pip
   freeze` (the LiteLLM version the install resolved to, decision 13), uv's version, `uname -a`, in
   `/logs/agent/install.txt`.
8. SWE-agent's state files in the container (mixin, `HOME_DIRS`): `/root/.swe-agent-env` (the registry: the submit
   stage, the editor's undo history), `/root/state.json`, `/root/model.patch` → `/logs/agent/home.tgz`. The
   trajectory is already in `/logs/agent/swe-agent-output/` and `swe-agent.trajectory.json`.

Not changed, and why:
- **Reasoning effort:** `--ak reasoning_effort=high` makes the adapter pass `"reasoning_effort": "high"` in
  `--agent.model.completion_kwargs` and patch `temperature: 1`, `top_p: null` into the config; it reaches the wire as
  `"temperature":1.0` and `"reasoning_effort":"high"`.
- **Shipped limits** (decision 13): 30 s per command, three timeouts in a row or 1,800 s of command time end the run,
  the blocklist refuses `make`, `vim`, `less`, … No step limit; LiteLLM's 600-s request timeout (retried).
- **No wait after the run** (`POST_EXIT_WAIT`): SWE-agent sends nothing after its last reply.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_swe_agent:MouseionSweAgent -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR> --api-format openai_chat_completions
     --ak version=3ea751c087f32b16e039a2233dd6eefecef325d5 --ak reasoning_effort=high --ak per_instance_cost_limit=0 ...
"""
from __future__ import annotations

import os
from typing import Any

from harbor.agents.installed.swe_agent import SweAgent
from mouseion_base import MouseionAgent

COMMIT = "3ea751c087f32b16e039a2233dd6eefecef325d5"
EXCLUDE_NEWER = os.environ.get("MOUSEION_EXCLUDE_NEWER", "2026-11-25T23:00:00Z")
INSTALL_MARK = "uv pip install /opt/sweagent-repo 'litellm[mcp]'"
RUN_LINE = "\nsweagent run "
REPO_DIR = "$(if [ -d /testbed ]; then echo /testbed; else pwd; fi)"
GIT_PRELUDE = (
    f'MOUSEION_REPO="{REPO_DIR}"\n'
    'if git -C "$MOUSEION_REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then\n'
    '  echo "existing repository: $MOUSEION_REPO" > /logs/agent/mouseion-git.txt\n'
    "else\n"
    '  { git -C "$MOUSEION_REPO" init -q && git -C "$MOUSEION_REPO" add -A && '
    'git -C "$MOUSEION_REPO" -c user.name=mouseion -c user.email=mouseion@localhost commit -q --allow-empty -m base '
    '&& echo "git init + one commit: $MOUSEION_REPO $(git -C "$MOUSEION_REPO" rev-parse HEAD)" '
    "> /logs/agent/mouseion-git.txt; } "
    '|| echo "git init failed: $MOUSEION_REPO" > /logs/agent/mouseion-git.txt\n'
    "fi\n")
_ENV = 'if [ -f "$HOME/.local/bin/env" ]; then . "$HOME/.local/bin/env"; else export PATH="$HOME/.local/bin:$PATH"; fi'


class MouseionSweAgent(MouseionAgent, SweAgent):
    HOME_DIRS = ("/root/.swe-agent-env", "/root/state.json", "/root/model.patch")
    INSTALL_RECORD = (f'{_ENV}; echo "exclude-newer: {EXCLUDE_NEWER or "(none)"}"; '
                      'echo "sweagent commit: $(git -C /opt/sweagent-repo rev-parse HEAD)"; uv --version; '
                      "uv pip freeze --python /opt/sweagent-venv/bin/python; cat /logs/agent/mouseion-git.txt; "
                      "uname -a")
    RUN_MARK = "sweagent run "

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self._version != COMMIT:
            raise ValueError(f"Mouseion's SWE-agent entry is pinned at {COMMIT}: pass --ak version={COMMIT}")
        if self.options.per_instance_cost_limit is None:
            self.options.per_instance_cost_limit = "0"

    def edit_command(self, command: str) -> str:
        if EXCLUDE_NEWER and INSTALL_MARK in command:
            command = command.replace(INSTALL_MARK, f"uv pip install --exclude-newer {EXCLUDE_NEWER} "
                                                    "/opt/sweagent-repo 'litellm[mcp]'", 1)
        if RUN_LINE in command:
            command = command.replace(RUN_LINE, "\n" + GIT_PRELUDE + "sweagent run --env.repo.reset=False ", 1)
        return command

    async def exec_as_root(self, environment, command: str, env: dict[str, str] | None = None,
                           cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        # the install runs as root: the same command edits as the mixin's exec_as_agent
        return await super().exec_as_root(environment, self.edit_command(command), env=env, cwd=cwd,
                                          timeout_sec=timeout_sec)
