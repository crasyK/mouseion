"""Mouseion's Harbor wrapper for the Continue CLI (`cn`) 1.5.47 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0 ships no Continue adapter, so this is our own `BaseInstalledAgent`, with the shared mixin
(mouseion_base.py) first, on the install idiom of Harbor's own Node adapters (research/continue-cli-versions/harbor.md;
the user's decisions 10–12 and item 36 of docs/overnight-2026-11-26.md). What it does:

1. **Install:** `curl` as root if missing (Harbor's `ensure_system_dependencies`); as the agent, nvm v0.40.2 and **Node
   22.23.1** through Harbor's `nvm_node_install_snippet` (decision 11: pinned; the version is on the wire, in the
   OpenAI SDK's `x-stainless-runtime-version` header), then `~/.mouseion-cn/` with this folder's `cn-package.json` and
   `cn-package-lock.json` (written by `printf | base64 -d`) and `npm ci --ignore-scripts`: the lock pins
   @continuedev/cli 1.5.47 by the tarball's integrity (sha512-gtpewV3R…ULDFw==, sha256 bcf43fd5…3724) and its four
   runtime dependencies as resolved on 2026-11-26 (`--ignore-scripts`: the package's `prepare` is a monorepo build);
   the bundle's sha256 is checked (`dist/index.js` 500cf1ae…e5d6: its minified class name is on the wire as
   `user-agent: ls/JS 5.23.2`); `cn` linked into `~/.local/bin`; `cn --version`.
2. **Config** (`~/.mouseion-cn/config.yaml`, written by a shell command so the mixin puts the trial's name into the URL):
   this folder's `cn-config.yaml` (the static check's run_cn.sh writes the same file) with the model = Harbor's model id
   without `openai/` (`kit.glm-5.3-flash`) and `apiBase` = Harbor's `--base-url` (`…/r/__TRIAL__/v1`): one model,
   `provider: openai` (Chat Completions), `apiKey: ${{ secrets.MOUSEION_PROXY_KEY }}` (resolved from the environment;
   the file holds no key), role `chat`, `requestOptions.extraBodyProperties: {reasoning_effort: high}` (decision 11
   and item 36: Continue has no effort setting for an OpenAI-compatible model; the property goes out as the body's
   last key). No `contextLength`, no `maxTokens` (windows as shipped: 200,000, compaction at about 121,000 estimated
   tokens, no `max_tokens` on the wire); no rules, MCP servers or hub blocks (they would call Continue's hub).
3. **Run:** `cn -p --auto --config ~/.mouseion-cn/config.yaml '<task>' </dev/null 2>/logs/agent/cn-stderr.txt |
   stdbuf -oL tee /logs/agent/cn.txt` in the task's working directory, with `MOUSEION_PROXY_KEY` (Harbor's
   `--api-key-name`) and `CONTINUE_CLI_ENABLE_TELEMETRY=0` (decision 11; OTel stays off anyway without `OTEL_*`) in
   its environment. `-p`: headless; `--auto` (item 36: without it headless mode offers no Write or Edit); the task
   verbatim as one shell-quoted word (`cn` treats only the exact text `/compact` as a command). cn's start-up GET of
   `https://api.continue.dev/cn/info?id=<machine-id hash>` (version check) has no off switch and stays (item 36); it
   never reaches the proxy.
4. **After the run:** `~/.continue` (the session with the whole history, `logs/cn.log`, `permissions.yaml`; no key in
   them, checked offline) as /logs/agent/home.tgz (HOME_DIRS); Node, cn, the bundle's sha256, `npm ls --all` and the
   config to install.txt. No POST_EXIT_WAIT: cn sends nothing after its last reply (no title in headless mode).

Not done: no ATIF trajectory (the recording is the record). git is not installed (the image's own, if any: cn's
system prompt reads `Is directory a git repo` from it; harnesses/continue-cli/1.5.47/NOTES.md, "For the user").

Use: PYTHONPATH=<this folder> harbor run -a mouseion_continue:MouseionContinue -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=1.5.47 ...

Continue is Copyright Continue Dev, Inc., Apache License 2.0; this wrapper copies none of its texts.
"""
from __future__ import annotations

import base64
import shlex
from pathlib import Path
from typing import override

from harbor.agents.agent_auth_resolution import ModelConnectionSpec, ProviderAccess
from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.agents.installed.node_install import nvm_node_install_snippet
from harbor.agents.options import InstalledAgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.model_api_format import ModelApiFormat

from mouseion_base import MouseionAgent

VERSION = "1.5.47"
NODE_VERSION = "22.23.1"
BUNDLE_SHA256 = "500cf1ae9637ba397fcb5ae0856fdd31b9ad49ba45a32e277477452be196e5d6"
KEY_ENV = "MOUSEION_PROXY_KEY"
HERE = Path(__file__).resolve().parent
CONFIG_TEMPLATE = (HERE / "cn-config.yaml").read_text()
PACKAGE_JSON = (HERE / "cn-package.json").read_bytes()
PACKAGE_LOCK = (HERE / "cn-package-lock.json").read_bytes()
DIR = "$HOME/.mouseion-cn"
NODE = '. "$HOME/.nvm/nvm.sh" --no-use && nvm use ' + NODE_VERSION + " >/dev/null"


def cn_config(base_url: str, model: str) -> str:
    """~/.mouseion-cn/config.yaml (checks/run_cn.sh of the entry writes the same, for the static check)."""
    assert "__BASE_URL__" in CONFIG_TEMPLATE and "__MODEL__" in CONFIG_TEMPLATE
    return CONFIG_TEMPLATE.replace("__BASE_URL__", base_url).replace("__MODEL__", model)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


INSTALL = (
    f"set -euo pipefail; {nvm_node_install_snippet(NODE_VERSION)} && "  # type: ignore[arg-type]
    f'mkdir -p {DIR} "$HOME/.local/bin" && cd {DIR} && '
    f"printf %s {_b64(PACKAGE_JSON)} | base64 -d > package.json && "
    f"printf %s {_b64(PACKAGE_LOCK)} | base64 -d > package-lock.json && "
    "npm ci --ignore-scripts --no-audit --no-fund && "
    f'echo "{BUNDLE_SHA256}  node_modules/@continuedev/cli/dist/index.js" | sha256sum -c - && '
    f'ln -sf {DIR}/node_modules/.bin/cn "$HOME/.local/bin/cn" && "$HOME/.local/bin/cn" --version'
)


class ContinueHeadless(BaseInstalledAgent):
    """`cn -p --auto` as an installed agent (Harbor has none); MouseionContinue adds the mixin in front of it."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        agent_provider_access=ProviderAccess(api_key_candidate_names=[KEY_ENV], base_url_candidate_names=[]),
        api_key_destination_names={"default": KEY_ENV},
        base_url_destination_names={"default": None},  # written into config.yaml, not into an environment variable
    )
    options_model = InstalledAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "mouseion-continue"

    @override
    def get_version_command(self) -> str | None:
        return f'{NODE} && "$HOME/.local/bin/cn" --version'

    @override
    def parse_version(self, stdout: str) -> str:
        return stdout.strip().splitlines()[-1].strip()

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        if (self._version or VERSION) != VERSION:
            raise ValueError(f"Mouseion's wrapper pins Continue CLI {VERSION}, not {self._version!r}")
        await self.ensure_system_dependencies(environment, ("curl",))
        await self.exec_as_agent(environment, command=INSTALL)

    def model_id(self) -> str:
        name = self.model_name or ""
        return name.split("/", 1)[1] if "/" in name else name

    def config_command(self) -> str:
        base = self.model_connection.execution_base_url
        if not base:
            raise ValueError("mouseion-continue needs --base-url (the proxy's http://<host>:8788/r/__TRIAL__/v1)")
        # __TRIAL__ stays in the text: the mixin replaces it in the command (one recording per trial)
        return f"mkdir -p {DIR} && printf %s {shlex.quote(cn_config(base, self.model_id()))} > {DIR}/config.yaml"

    @override
    @with_prompt_template
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await self.exec_as_agent(environment, command=self.config_command())
        key = self.model_connection.api_key or ""
        logs = self.environment_logs_dir
        await self.exec_as_agent(environment, env={KEY_ENV: key, "CONTINUE_CLI_ENABLE_TELEMETRY": "0"}, command=(
            f'{NODE} && "$HOME/.local/bin/cn" -p --auto --config {DIR}/config.yaml '
            f"{shlex.quote(instruction)} </dev/null 2>{logs}/cn-stderr.txt | stdbuf -oL tee {logs}/cn.txt"))

    @override
    def populate_context_post_run(self, context: AgentContext) -> None:
        pass


class MouseionContinue(MouseionAgent, ContinueHeadless):
    HOME_DIRS = ("$HOME/.continue",)
    INSTALL_RECORD = (f'{NODE}; node --version; "$HOME/.local/bin/cn" --version; cd {DIR} && '
                      "sha256sum node_modules/@continuedev/cli/dist/index.js && npm ls --all; cat config.yaml")
    RUN_MARK = "-p --auto --config"
