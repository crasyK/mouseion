"""Mouseion's Harbor wrapper for mini-swe-agent 2.4.6 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `MiniSweAgent` adapter (`harbor/agents/installed/mini_swe_agent.py`) as shipped, with
`harbor_ext/mouseion_base.py`'s shared behaviour and one change of its own
(research/mini-swe-agent-versions/harbor.md §5):

1. One recording id per trial (mixin): `__TRIAL__` in the base URL becomes the trial's folder name. The adapter puts
   the URL in two places, both handled by the mixin's `exec_as_agent`: the command line
   (`-c model.model_kwargs.api_base=<url>`, which is what LiteLLM uses) and the environment (`OPENAI_BASE_URL`,
   unused by LiteLLM once `api_base` is given).
2. **The dependency resolution is frozen** (`EXCLUDE_NEWER`, default 2026-11-25T23:00:00Z): Harbor installs
   `uv tool install --python 3.12 mini-swe-agent==2.4.6 --with 'litellm[mcp]' --with orjson --with fastapi`, which
   takes whatever LiteLLM and OpenAI SDK are newest at install time, and LiteLLM releases almost daily. LiteLLM writes
   the request bytes (it re-sends the assistant message as its own `Message.model_dump()`, decides whether
   `reasoning_effort` is sent, and its OpenAI SDK sets the headers). The rebuild's static check ran against the
   resolution of that moment (litellm 1.111.0, openai 3.59.0, httpx 0.28.1; `research/mini-swe-agent-versions/
   README.md`), so the wrapper adds `--exclude-newer <EXCLUDE_NEWER>` to the `uv tool install`. Set the environment
   variable `MOUSEION_EXCLUDE_NEWER=` (empty) to install as Harbor ships instead (NOTES.md, "For the user").
3. What was installed (mixin, `INSTALL_RECORD`): uv's version, the tool list with its extra packages, and the tool
   environment's full `uv pip freeze`, in `/logs/agent/install.txt`.
4. mini-swe-agent's global config dir (`$HOME/.config/mini-swe-agent`: its `.env`; nothing else is written there in a
   Harbor run, the trajectory already goes to `/logs/agent/mini-swe-agent.trajectory.json`) is saved as
   `/logs/agent/home.tgz` (mixin, `HOME_DIRS`).

Not changed, and why:
- **Reasoning effort:** `harbor run --ak reasoning_effort=high` (or `--effort high`) makes the adapter pass
  `-c model.model_kwargs.reasoning_effort=high`. Under `drop_params: true` (mini.yaml) LiteLLM 1.111.0 still sends it
  for an unknown `openai/` model (`OpenAIUnknownModelConfig`, "typically a LiteLLM proxy alias"), so it reaches the
  wire as `"reasoning_effort":"high"` with no model registry (the board needed one under LiteLLM 1.103.5).
- **No wait after the run** (`POST_EXIT_WAIT`): mini-swe-agent sends nothing after its last reply (no title, no
  summary; cost tracking is a local lookup that fails quietly under `MSWEA_COST_TRACKING=ignore_errors`).
- `--cost-limit 0`, `--exit-immediately`, `--yolo`, `X-Session-ID` header, LiteLLM timeout 3600 s: as Harbor sets them.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_mini:MouseionMini -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR> --api-format openai_chat_completions
     --ak version=2.4.6 --ak reasoning_effort=high ...
"""
from __future__ import annotations

import os

from harbor.agents.installed.mini_swe_agent import MiniSweAgent
from mouseion_base import MouseionAgent

EXCLUDE_NEWER = os.environ.get("MOUSEION_EXCLUDE_NEWER", "2026-11-25T23:00:00Z")
INSTALL_MARK = "uv tool install --python 3.12 mini-swe-agent"
_ENV = 'if [ -f "$HOME/.local/bin/env" ]; then . "$HOME/.local/bin/env"; else export PATH="$HOME/.local/bin:$PATH"; fi'


class MouseionMini(MouseionAgent, MiniSweAgent):
    HOME_DIRS = ('"$HOME/.config/mini-swe-agent"',)
    INSTALL_RECORD = (f'{_ENV}; echo "exclude-newer: {EXCLUDE_NEWER or "(none)"}"; uv --version; '
                      "uv tool list --show-with --show-version-specifiers; "
                      'uv pip freeze --python "$(uv tool dir)/mini-swe-agent/bin/python"; uname -a')
    RUN_MARK = "mini-swe-agent --yolo"

    def edit_command(self, command: str) -> str:
        if EXCLUDE_NEWER and INSTALL_MARK in command:
            command = command.replace(INSTALL_MARK, f"uv tool install --exclude-newer {EXCLUDE_NEWER} --python 3.12 "
                                                    "mini-swe-agent", 1)
        return command
