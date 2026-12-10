"""Mouseion's Harbor wrapper for DeepSeek Harness (dsh) 0.2.2-rc.1 (recording run 1, prepared 2026-11-27).

Harbor 0.27.0 ships no dsh adapter, so this is our own `BaseInstalledAgent`, with the shared mixin
(mouseion_base.py) first. It is modelled on the Harness Leaderboard's `HFDeepSeekHarness` (Harbor 0.24; read in the
research, research/dsh-versions/harbor.md) and on Harbor's own Node adapters for the install idiom. What it does:

1. **Install** (as the board): `curl` as root if missing; as the agent, nvm v0.40.2 + Node 24 (dsh's `engines` asks for
   >=24.9.0) through Harbor's `nvm_node_install_snippet(24)`, then `npm install -g @deepseek-ai/dsh@0.2.2-rc.1` and
   `dsh --version`. dsh's dependencies come in by their caret ranges as npm resolves them on the day (pi-ai `^1.3.0`:
   1.6.1 on 2026-11-26/27, with openai 7.59.0); `npm ls -g --all` goes to /logs/agent/install.txt, so the resolution
   of each trial is on record (the user's decision 11, docs/overnight-2026-11-26.md item 16). Not pinned further on
   purpose: what an npm user gets.
2. **The profile patch** (`dsh-patch.yml`, this folder; research/dsh-versions/harbor.md): route `mouseion` of
   dsh-llm-pi-ai, `api: openai-completions`, base URL = Harbor's `--base-url` with `__TRIAL__` replaced by the trial's
   name (one recording per trial), key from `MOUSEION_PROXY_KEY` (Harbor's `--api-key-name`), route effort `high`,
   `compat.supportsDeveloperRole: false` (bodies match across pi-ai 1.5.0–1.6.1 only with it), one model = Harbor's
   model id without its `openai/` prefix (`kit.glm-5.3-flash`) with `reasoningEfforts` low…max declared (without them
   dsh treats the model as non-reasoning and refuses a route effort); no `contextWindow`, `maxTokens` or `input`
   (dsh's defaults 1,000,000 / 128,000 / text, as shipped: the user's decision); `agent-default-model` → that route;
   `tool-web` search off (it needs a DeepSeek key), fetch on. Uploaded to /tmp/mouseion-dsh-patch.yml.
3. **Run** (the board's command): `. ~/.nvm/nvm.sh --no-use && nvm use 24 >/dev/null && DSH_HOME=/tmp/mouseion-dsh-home
   dsh headless --patch /tmp/mouseion-dsh-patch.yml --json --permission-mode danger-full-access -- <task> </dev/null
   2>/logs/agent/dsh-stderr.txt | stdbuf -oL tee /logs/agent/dsh.jsonl`, the task as one shell-quoted word after `--`,
   with `MOUSEION_PROXY_KEY` in the command's environment. Telemetry at dsh's default (FEEDBACK_ONLY: nothing is sent
   without /feedback; research/dsh-versions/side-calls.md).
4. **After the run:** `/tmp/mouseion-dsh-home` (sessions in zstd JSONL with every message, reasoning, raw arguments and
   the title request) is saved as /logs/agent/home.tgz (HOME_DIRS); Node, dsh and the npm tree to install.txt. No
   POST_EXIT_WAIT: the title request goes out alongside the first request, and nothing follows the last reply.

Not done: no ATIF trajectory (the recorder's recording is the record; dsh's --json stream is kept in dsh.jsonl).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_dsh:MouseionDsh -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --ak version=0.2.2-rc.1 ...
"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import override

from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.agent_auth_resolution import ModelConnectionSpec, ProviderAccess
from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.agents.installed.node_install import nvm_node_install_snippet
from harbor.agents.options import InstalledAgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.model_api_format import ModelApiFormat

from mouseion_base import MouseionAgent

PACKAGE = "@deepseek-ai/dsh"
VERSION = "0.2.2-rc.1"
KEY_ENV = "MOUSEION_PROXY_KEY"
PATCH_REMOTE = "/tmp/mouseion-dsh-patch.yml"
DSH_HOME = "/tmp/mouseion-dsh-home"
NODE = ". ~/.nvm/nvm.sh --no-use && nvm use 24 >/dev/null"
PATCH_TEMPLATE = Path(__file__).with_name("dsh-patch.yml")


class DshHeadless(BaseInstalledAgent):
    """dsh's headless profile as an installed agent (Harbor has none); MouseionDsh adds the mixin in front of it."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        agent_provider_access=ProviderAccess(api_key_candidate_names=[KEY_ENV], base_url_candidate_names=[]),
        api_key_destination_names={"default": KEY_ENV},
        base_url_destination_names={"default": None},  # written into the patch, not into an environment variable
    )
    options_model = InstalledAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "mouseion-dsh"

    @override
    def get_version_command(self) -> str | None:
        return f"{NODE} && dsh --version"

    @override
    def parse_version(self, stdout: str) -> str:
        return stdout.strip().splitlines()[-1].strip()

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        await self.ensure_system_dependencies(environment, ("curl",))
        await self.exec_as_agent(environment, command=(
            f"set -euo pipefail; {nvm_node_install_snippet(24)} && npm install -g {PACKAGE}@{self._version or VERSION} && dsh --version"))

    def model_id(self) -> str:
        name = self.model_name or ""
        return name.split("/", 1)[1] if "/" in name else name

    def profile_patch(self) -> str:
        base = self.model_connection.execution_base_url
        if not base:
            raise ValueError("mouseion-dsh needs --base-url (the proxy's http://<host>:8788/r/__TRIAL__/v1)")
        text = PATCH_TEMPLATE.read_text()
        assert "__BASE_URL__" in text and "kit.glm-5.3-flash" in text
        return text.replace("__BASE_URL__", self.trial_url(base)).replace("kit.glm-5.3-flash", self.model_id())

    @override
    @with_prompt_template
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await self._upload_config_text(environment, content=self.profile_patch(), remote_path=PATCH_REMOTE, filename="dsh-patch.yml")
        key = self.model_connection.api_key or ""
        logs = self.environment_logs_dir
        await self.exec_as_agent(environment, env={KEY_ENV: key}, command=(
            f"{NODE} && DSH_HOME={DSH_HOME} dsh headless --patch {PATCH_REMOTE} --json "
            f"--permission-mode danger-full-access -- {shlex.quote(instruction)} </dev/null 2>{logs}/dsh-stderr.txt | "
            f"stdbuf -oL tee {logs}/dsh.jsonl"))

    @override
    def populate_context_post_run(self, context: AgentContext) -> None:
        pass


class MouseionDsh(MouseionAgent, DshHeadless):
    HOME_DIRS = (DSH_HOME,)
    INSTALL_RECORD = f"{NODE}; node --version; dsh --version; npm ls -g --all"
    RUN_MARK = "dsh headless"
