"""Mouseion's Harbor wrapper for Prospero 0.24.0 (recording run 1, 2026-12-10; specialized round 2, batch 4).

Harbor 0.27.0 ships no Prospero adapter and Prospero ships none for Harbor, so this is our own `BaseInstalledAgent`
with the shared mixin (mouseion_base.py) first, modelled on runs/2026-11-27-dsh-rec1/mouseion_dsh.py. Prospero is
GUI-first, but 0.24.0 has a batch mode, `prospero run PROMPT` (one turn, JSON lines on stdout, exit 0 done / 1 error /
3 budget / 130 cancelled), which needs no window and no X server (research/prospero-versions/harbor.md). What it does:

1. **Install:** the release asset prospero-0.24.0-linux-x86_64.tar.gz (sha256 89ffa830…a0, checked on the PC before
   the run by record-prospero.sh and again here in the container) is uploaded from the PC (`MOUSEION_PROSPERO_TGZ`),
   unpacked to /opt and linked as /usr/local/bin/prospero; `prospero --version`. The binary needs glibc ≥ 2.34; every
   task image of the set has it.
2. **Config** (`~/.config/prospero/prospero.ini`, Prospero's own file): one endpoint `proxy` whose url is Harbor's
   `--base-url` with `__TRIAL__` replaced by the trial's name and whose key is `env:MOUSEION_PROXY_KEY`; the model
   Harbor names without its `openai/` prefix, with `effort = high` sent as `reasoning.effort` (OpenRouter's form).
   Nothing else: step budget, shell timeout, compaction and the rest at Prospero's defaults.
3. **Run:** `prospero run <task>` in the task's working directory, stdout to /logs/agent/prospero.jsonl, stderr to
   prospero-stderr.txt, `MOUSEION_PROXY_KEY` in the command's environment (the container's commands could read it,
   as in every coding round).
4. **After the run:** `~/.local/state/prospero` (the session: events.jsonl with every request attempt, reply, tool
   start and end, nudge and notice, and out/<call>.log, each shell command's raw output) and `~/.config/prospero` are
   saved as /logs/agent/home.tgz (HOME_DIRS, `~` expanded by the shell); `prospero --version` and the sha to
   install.txt. No POST_EXIT_WAIT: `prospero run` sends no title or other side request (research/side-calls.md).

Use: PYTHONPATH=<this folder> MOUSEION_PROSPERO_TGZ=<tarball> harbor run -a mouseion_prospero:MouseionProspero
     -m openai/z-ai/glm-5.3-flash --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --api-format openai_chat_completions ...
"""
from __future__ import annotations

import os
import shlex
from typing import override

from harbor.agents.agent_auth_resolution import ModelConnectionSpec, ProviderAccess
from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.agents.options import InstalledAgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.model_api_format import ModelApiFormat

from mouseion_base import MouseionAgent

VERSION = "0.24.0"
ASSET = f"prospero-{VERSION}-linux-x86_64"
SHA256 = "89ffa830d6a3fb7966ed9083ce7e9e25994b19c636eceaf5fd59d61edfe993a0"
KEY_ENV = "MOUSEION_PROXY_KEY"
TGZ_REMOTE = f"/tmp/{ASSET}.tar.gz"
INI_REMOTE = "/tmp/mouseion-prospero.ini"


def ini(url: str, model: str) -> str:
    return (f"model = proxy/{model}\n\n[endpoint proxy]\nurl = {url}\nkey = env:{KEY_ENV}\n\n"
            f"[model {model}]\neffort = high\neffort_as = reasoning.effort\n")


class ProsperoRun(BaseInstalledAgent):
    """`prospero run` as an installed agent (Harbor has none); MouseionProspero adds the mixin in front of it."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        agent_provider_access=ProviderAccess(api_key_candidate_names=[KEY_ENV], base_url_candidate_names=[]),
        api_key_destination_names={"default": KEY_ENV},
        base_url_destination_names={"default": None},  # written into prospero.ini, not into an environment variable
    )
    options_model = InstalledAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "mouseion-prospero"

    @override
    def get_version_command(self) -> str | None:
        return "prospero --version"

    @override
    def parse_version(self, stdout: str) -> str:
        return stdout.strip().splitlines()[-1].strip()

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        tgz = os.environ.get("MOUSEION_PROSPERO_TGZ")
        if not tgz:
            raise ValueError("mouseion-prospero needs MOUSEION_PROSPERO_TGZ (the release tarball on the PC)")
        await environment.upload_file(tgz, TGZ_REMOTE)
        await self.exec_as_root(environment, command=(
            f"set -e; echo '{SHA256}  {TGZ_REMOTE}' | sha256sum -c - && tar -xzf {TGZ_REMOTE} -C /opt && "
            f"ln -sf /opt/{ASSET}/prospero /usr/local/bin/prospero && rm -f {TGZ_REMOTE} && prospero --version"))

    def model_id(self) -> str:
        name = self.model_name or ""
        return name.split("/", 1)[1] if "/" in name else name

    @override
    @with_prompt_template
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        base = self.model_connection.execution_base_url
        if not base:
            raise ValueError("mouseion-prospero needs --base-url (the proxy's http://<host>:8789/r/__TRIAL__/v1)")
        await self._upload_config_text(environment, content=ini(self.trial_url(base), self.model_id()),
                                       remote_path=INI_REMOTE, filename="prospero.ini")
        key = self.model_connection.api_key or ""
        logs = self.environment_logs_dir
        await self.exec_as_agent(environment, env={KEY_ENV: key}, command=(
            f"mkdir -p ~/.config/prospero && cp {INI_REMOTE} ~/.config/prospero/prospero.ini && "
            f"prospero run {shlex.quote(instruction)} </dev/null >{logs}/prospero.jsonl 2>{logs}/prospero-stderr.txt; "
            f"echo \"exit $?\" >>{logs}/prospero-stderr.txt"))

    @override
    def populate_context_post_run(self, context: AgentContext) -> None:
        pass


class MouseionProspero(MouseionAgent, ProsperoRun):
    HOME_DIRS = ("~/.local/state/prospero", "~/.config/prospero")
    INSTALL_RECORD = f"prospero --version; echo 'asset {ASSET}.tar.gz sha256 {SHA256}'; ldd --version | head -1"
    RUN_MARK = "prospero run"
