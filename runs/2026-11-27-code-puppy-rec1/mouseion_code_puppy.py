"""Mouseion's Harbor wrapper for Code Puppy 0.0.971 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `CodePuppy` adapter (harbor/agents/installed/code_puppy.py: curl, coreutils and ripgrep, then
uv and `uv tool install --python 3.13 code-puppy==<version>`; `$HOME/.code_puppy/extra_models.json` with a
`custom_openai` entry for the base URL and `puppy.cfg` with Harbor's required keys; then `code-puppy --yolo true
--disable-ask-user-question --usage-file /logs/agent/code-puppy-usage.json --model openai/kit.glm-5.3-flash --prompt
<task> 2>&1 </dev/null | stdbuf -oL tee /logs/agent/code-puppy.txt` with `CODE_PUPPY_API_KEY`, and a guard that
fails the trial when no usage file was written) as shipped, through the shared mixin (mouseion_base.py), with these
changes and nothing else (research/code-puppy-versions/harbor.md §4):
1. One recording id per trial: the base URL travels inside the base64 of extra_models.json, which the mixin's
   command rewrite can't see, so `_build_model_definition` passes it through `trial_url()` first.
2. Effort (decision 11; overnight item 36): `_render_puppy_cfg` adds
   `model_settings_openai_kit_glm_5_3_flash_glm_reasoning_effort = high`. Harbor's own `…_reasoning_effort = high`
   line stays as shipped; Code Puppy drops it for this model and would send `"reasoning_effort": "max"` (its GLM
   default), so without the added line the wire would not carry high. Zhipu's `thinking` object stays (as shipped;
   KIT accepts both, overnight item 35).
3. Dependencies frozen at the 2026-11-26 resolution every capture used (the user's decision, overnight item 36):
   uv pinned (`astral.sh/uv/0.11.29/install.sh`), Python 3.13.14 (its patch level is on the wire in
   `x-stainless-runtime-version`), and `uv tool install` with constraints-0.0.971.txt (the other 122 packages of
   research/code-puppy-versions/uv-tool-freeze-0.0.971.txt) written to /tmp first.
4. After the run, `code-puppy --version`, uv's and the tool Python's versions and `uv pip freeze` of the tool's
   environment go to /logs/agent/install.txt, and `$HOME/.code_puppy` (the autosaved session, the spilled tool
   results the replay's `read_tool_result` calls read, logs) to /logs/agent/home.tgz.

Unchanged on purpose: the version through `--ak version=0.0.971`; the task as Harbor passes it (Code Puppy flattens
it to one line: kept and flagged, the user's decision); the window and output cap as shipped (128,000 tokens
assumed, `max_completion_tokens` 19,200, compaction at 108,800); the PyPI version check (not telemetry, never reaches
the model endpoint); the destructive-command guards as shipped (on; `</dev/null` makes them block without asking).
No POST_EXIT_WAIT: headless Code Puppy sends nothing after its last reply (no title, no summary). A background
sub-agent (`invoke_agent` with `background: true`) could race the teardown; none in the research's runs.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_code_puppy:MouseionCodePuppy -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=0.0.971 --ak reasoning_effort=high ...
"""
from __future__ import annotations

import base64
import shlex
from pathlib import Path
from typing import Any

from harbor.agents.installed.code_puppy import CodePuppy

from mouseion_base import MouseionAgent

HERE = Path(__file__).resolve().parent
UV_VERSION = "0.11.29"
PYTHON = "3.13.14"
CONSTRAINTS = "/tmp/mouseion-code-puppy-constraints.txt"


class MouseionCodePuppy(MouseionAgent, CodePuppy):
    HOME_DIRS = ("$HOME/.code_puppy",)
    INSTALL_RECORD = (
        'export PATH="$HOME/.local/bin:$PATH"; code-puppy --version; uv --version; '
        'd="$(uv tool dir)/code-puppy"; "$d/bin/python" --version; uv pip freeze --python "$d/bin/python"'
    )

    def _build_model_definition(self, provider: str, model_id: str) -> tuple[dict[str, Any], dict[str, str]]:
        definition, env = super()._build_model_definition(provider, model_id)
        endpoint = definition.get("custom_endpoint")
        if isinstance(endpoint, dict) and isinstance(endpoint.get("url"), str):
            endpoint["url"] = self.trial_url(endpoint["url"])
        return definition, env

    def _render_puppy_cfg(self, alias: str) -> str:
        text = super()._render_puppy_cfg(alias)
        setting = alias.replace(".", "_").replace("-", "_").replace("/", "_").lower()
        return text + f"model_settings_{setting}_glm_reasoning_effort = high\n"

    async def install(self, environment) -> None:
        await self.ensure_system_dependencies(environment, ("curl", "ca_certificates", "coreutils", "ripgrep"))
        pins = base64.b64encode((HERE / "constraints-0.0.971.txt").read_bytes()).decode()
        version_spec = f"=={self._version}" if self._version else ""
        await self.exec_as_agent(
            environment,
            command=(
                "set -euo pipefail; "
                f"printf '%s' {shlex.quote(pins)} | base64 -d > {CONSTRAINTS} && "
                f"curl -LsSf https://astral.sh/uv/{UV_VERSION}/install.sh | sh && "
                f"{self._PATH_EXPORT} && "
                f"uv tool install --python {PYTHON} --constraints {CONSTRAINTS} code-puppy{version_spec} && "
                "code-puppy --version"
            ),
        )
