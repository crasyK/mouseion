"""Mouseion's Harbor wrapper for the OpenHands Software Agent SDK 1.64.1 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `OpenHandsSDK` adapter (`harbor/agents/installed/openhands_sdk.py`, which uploads Harbor's runner
script `openhands_sdk_runner.py` as /installed-agent/run_agent.py) as shipped, with `harbor_ext/mouseion_base.py`'s
shared behaviour and one change of its own (research/openhands-versions/harbor.md §5; the user's decision, overnight
item 18):

1. One recording id per trial (mixin): `__TRIAL__` in the base URL becomes the trial's folder name. The adapter puts
   the URL only in the run's environment (`LLM_BASE_URL`), which the mixin's `exec_as_agent` fills.
2. **The dependency resolution is frozen** (`EXCLUDE_NEWER`, default 2026-11-26T00:00:00Z): the adapter installs
   `uv pip install openhands-sdk==1.64.1 openhands-tools==1.64.1 fastapi`, and the SDK's ranges let LiteLLM
   (`>=1.108.3,<1.109`), the OpenAI SDK and fastapi float. LiteLLM and the OpenAI SDK write the body's key order, decide
   whether `reasoning_effort` is sent and set the headers; the static check ran on the resolution of that date
   (litellm 1.108.18, openai 2.54.0, httpx 0.28.1, pydantic 2.14.4). So the wrapper adds `--exclude-newer
   <EXCLUDE_NEWER>` to that `uv pip install`. `MOUSEION_EXCLUDE_NEWER=` (empty) installs as Harbor ships instead.
3. What was installed (mixin, `INSTALL_RECORD`): uv's version, the SDK's version, the venv's full `uv pip freeze`,
   whether tmux exists (it decides the terminal tool's backend, whose output bytes differ), uname, in
   `/logs/agent/install.txt`.
4. `$HOME/.openhands` (a profiles lock; SOUL.md if one existed) is saved as `/logs/agent/home.tgz` (mixin,
   `HOME_DIRS`). The conversation itself is in memory only; Harbor's runner writes the trajectory to
   /logs/agent/trajectory.json.

Not changed, and why:
- **Version and effort come from the command line**, as Harbor takes them: `--ak version=1.64.1` pins the two
  packages; `--ak reasoning_effort=high` sets LLM_REASONING_EFFORT, which the SDK drops for a model it doesn't know
  unless `--ak config={"capability_overrides":{"supports_reasoning_effort":true}}` (merged by Harbor into LLM_CONFIG
  with `api_mode: chat`) tells it the model supports it: then the body carries `"reasoning_effort":"high"` after
  `tools` (decision 18).
- **No wait after the run** (`POST_EXIT_WAIT`): the SDK sends nothing after `conversation.run()` returns (no title,
  no summary, no condenser under Harbor's runner; research/openhands-versions/side-calls.md).
- Condenser (none), skills (the eight user skill directories, empty in a Terminal-Bench container), AGENTS.md (not
  loaded), tmux (none installed by Harbor): Harbor's configuration of the harness, kept.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_openhands_sdk:MouseionOpenHandsSDK -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR> --api-format openai_chat_completions
     --ak version=1.64.1 --ak reasoning_effort=high
     --ak 'config={"capability_overrides":{"supports_reasoning_effort":true}}' ...
"""
from __future__ import annotations

import os

from harbor.agents.installed.openhands_sdk import OpenHandsSDK
from mouseion_base import MouseionAgent

EXCLUDE_NEWER = os.environ.get("MOUSEION_EXCLUDE_NEWER", "2026-11-26T00:00:00Z")
INSTALL_MARK = "uv pip install openhands-sdk"
VENV = "/opt/openhands-sdk-venv"


class MouseionOpenHandsSDK(MouseionAgent, OpenHandsSDK):
    HOME_DIRS = ('"$HOME/.openhands"',)
    INSTALL_RECORD = (f'echo "exclude-newer: {EXCLUDE_NEWER or "(none)"}"; '
                      'PATH="$HOME/.local/bin:$PATH" uv --version; '
                      f"{VENV}/bin/python -c 'import openhands.sdk as s; print(\"openhands-sdk\", s.__version__)'; "
                      f'PATH="$HOME/.local/bin:$PATH" uv pip freeze --python {VENV}/bin/python; '
                      'echo "tmux: $(command -v tmux || echo none)"; uname -a')
    RUN_MARK = "/installed-agent/run_agent.py"

    def edit_command(self, command: str) -> str:
        if EXCLUDE_NEWER and INSTALL_MARK in command:
            command = command.replace(INSTALL_MARK, f"uv pip install --exclude-newer {EXCLUDE_NEWER} openhands-sdk", 1)
        return command
