"""Mouseion's Harbor wrapper for omp (oh-my-pi) 19.2.1 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0 ships no omp adapter, so this is our own `BaseInstalledAgent`, with the shared mixin (mouseion_base.py)
first, modelled on Harbor's `pi` adapter (omp keeps pi's CLI shape and pi's config variable `PI_CODING_AGENT_DIR`) and on
runs/2026-11-25-pi-rec1/mouseion_pi.py; the design is research/omp-versions/harbor.md. Every change against Harbor's
`Pi` adapter, and why:

1. **Install** the release binary, not npm: as root, `curl -fsSL` of
   github.com/can1357/oh-my-pi/releases/download/v19.2.1/omp-linux-x64 to /usr/local/bin/omp, checked against the
   release's sha256 (e8b937f9…ca94feca; the install fails on any other), `chmod +x`; then `omp --version` as the agent.
   The npm package is TypeScript run by Bun; the binary is what omp's own installer ships (Bun-compiled, its Rust addon
   embedded and unpacked to ~/.omp/natives/19.2.1 on the first start). No Node. Pinned (the user's decision 11).
2. **Config** in YAML, uploaded to /tmp/harbor-omp-agent/ (`PI_CODING_AGENT_DIR`): models.yml (this folder's
   omp-models.yml: provider `kit`, `api: openai-completions`, base URL = Harbor's `--base-url` with `__TRIAL__` replaced
   by the trial's name, `apiKey: MOUSEION_PROXY_KEY` (a variable name, not the key), the model with `reasoning: true`,
   `contextWindow` 200000 and `maxTokens` 16384) and config.yml (omp-config.yml: `modelRoles.default`, OTLP export and
   the update check off). omp reads models.yml (a models.json would be migrated on start, a side effect we don't want).
3. **The window and output limit** are written explicitly (200,000 / 16,384): omp's defaults for an unknown custom model,
   written down so the compaction point (170,000) and `max_completion_tokens` are on record; as shipped (decision 11).
4. **Provider id `kit`**, not `harbor-endpoint`: it is part of the bytes (`- Model: kit/kit.glm-5.3-flash` in the
   system prompt); fixed and recorded.
5. **Command:** `PI_CODING_AGENT_DIR=/tmp/harbor-omp-agent OMP_PROMPT_PERTURBATION=0 omp -p --mode json
   --model kit/kit.glm-5.3-flash --thinking high --session-dir /logs/agent/omp/sessions -- <task> </dev/null`, the task
   one shell-quoted word after `--` (checked offline: a task that starts with `--` reaches the model verbatim);
   `--thinking high` gives `reasoning_effort: "high"` (effort through omp's own settings, decision 11, item 24).
   stderr to /logs/agent/omp-stderr.txt; the JSON event stream without its `message_update` events (as Harbor's pi
   adapter filters them) to /logs/agent/omp.jsonl.
6. **Environment:** `MOUSEION_PROXY_KEY` (Harbor's `--api-key-name`), `OMP_PROMPT_PERTURBATION=0` (perturbation is off
   by default; the variable makes sure no catalog rule turns it on: it would key the prompt's prose to the install id),
   `PI_NO_TITLE` unset (titles and title cards are part of what omp sends: as shipped, decision 11, item 25).
   Telemetry: OTLP export off in config.yml (it only exports with an endpoint configured; no model byte changes, checked
   offline); `dev.autoqa` stays on, because turning it off removes a paragraph of the system prompt.
7. **After the run:** /tmp/harbor-omp-agent (its databases) and ~/.omp/logs are saved as /logs/agent/home.tgz
   (HOME_DIRS); `omp --version` and the binary's sha256 to install.txt. Sessions are already in /logs/agent/omp.
8. **No POST_EXIT_WAIT:** print mode waits for the session to go idle, then disposal aborts title generation in flight
   (research/omp-versions/harbor.md item 11): nothing is sent after the process exits; a title or card request still
   open at the end is cut by omp itself, and the replay accepts it.
9. **No ATIF trajectory** (the recorder's recording is the record; omp's session JSONL is kept).

Not used: `--no-title`, `--offline`, `--no-lsp`, `--tools` (each changes the bytes; the user's decision: as shipped).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_omp:MouseionOmp -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --ak version=19.2.1 ...
"""
from __future__ import annotations

import shlex
from pathlib import Path
from typing import override

from harbor.agents.capabilities import AgentCapabilities
from harbor.agents.agent_auth_resolution import ModelConnectionSpec, ProviderAccess
from harbor.agents.installed.base import BaseInstalledAgent, with_prompt_template
from harbor.agents.options import InstalledAgentOptions
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.model_api_format import ModelApiFormat

from mouseion_base import MouseionAgent

VERSION = "19.2.1"
SHA256 = "e8b937f9bf023baa147bdd300ad5421af0a6ef8b1f350c47a9a93d5fca94feca"
URL = "https://github.com/can1357/oh-my-pi/releases/download/v{v}/omp-linux-x64"
KEY_ENV = "MOUSEION_PROXY_KEY"
PROVIDER = "kit"
AGENT_DIR = "/tmp/harbor-omp-agent"
HERE = Path(__file__).parent
MODELS_TEMPLATE = HERE / "omp-models.yml"
CONFIG_TEMPLATE = HERE / "omp-config.yml"


class OmpPrint(BaseInstalledAgent):
    """omp's print mode as an installed agent (Harbor has none); MouseionOmp adds the mixin in front of it."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        agent_provider_access=ProviderAccess(api_key_candidate_names=[KEY_ENV], base_url_candidate_names=[]),
        api_key_destination_names={"default": KEY_ENV},
        base_url_destination_names={"default": None},  # written into models.yml, not into an environment variable
    )
    options_model = InstalledAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "mouseion-omp"

    @override
    def get_version_command(self) -> str | None:
        return "omp --version"

    @override
    def parse_version(self, stdout: str) -> str:
        return stdout.strip().splitlines()[-1].strip()

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        version = self._version or VERSION
        if version != VERSION:
            raise ValueError(f"mouseion-omp pins omp {VERSION} (sha256-checked); asked for {version}")
        await self.ensure_system_dependencies(environment, ("curl",))
        await self.exec_as_root(environment, command=(
            f"set -euo pipefail; curl -fsSL -o /usr/local/bin/omp.download {shlex.quote(URL.format(v=VERSION))} && "
            f"echo '{SHA256}  /usr/local/bin/omp.download' | sha256sum -c - && "
            "mv /usr/local/bin/omp.download /usr/local/bin/omp && chmod 0755 /usr/local/bin/omp"))
        await self.exec_as_agent(environment, command="omp --version")

    def model_id(self) -> str:
        name = self.model_name or ""
        return name.split("/", 1)[1] if "/" in name else name

    def models_yml(self) -> str:
        base = self.model_connection.execution_base_url
        if not base:
            raise ValueError("mouseion-omp needs --base-url (the proxy's http://<host>:8788/r/__TRIAL__/v1)")
        text = MODELS_TEMPLATE.read_text()
        assert "__BASE_URL__" in text and "kit.glm-5.3-flash" in text
        return text.replace("__BASE_URL__", self.trial_url(base)).replace("kit.glm-5.3-flash", self.model_id())

    def config_yml(self) -> str:
        text = CONFIG_TEMPLATE.read_text()
        return text.replace("kit/kit.glm-5.3-flash", f"{PROVIDER}/{self.model_id()}")

    @override
    @with_prompt_template
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await self.exec_as_agent(environment, command=f"mkdir -p {AGENT_DIR}")
        await self._upload_config_text(environment, content=self.models_yml(), remote_path=f"{AGENT_DIR}/models.yml", filename="models.yml")
        await self._upload_config_text(environment, content=self.config_yml(), remote_path=f"{AGENT_DIR}/config.yml", filename="config.yml")
        key = self.model_connection.api_key or ""
        logs = self.environment_logs_dir
        await self.exec_as_agent(environment, env={KEY_ENV: key}, command=(
            f"mkdir -p {logs}/omp/sessions && PI_CODING_AGENT_DIR={AGENT_DIR} OMP_PROMPT_PERTURBATION=0 "
            f"omp -p --mode json --model {PROVIDER}/{shlex.quote(self.model_id())} --thinking high "
            f"--session-dir {logs}/omp/sessions -- {shlex.quote(instruction)} </dev/null 2>{logs}/omp-stderr.txt | "
            f"{{ grep --line-buffered -v '\"type\":\"message_update\"' || true; }} > {logs}/omp.jsonl"))

    @override
    def populate_context_post_run(self, context: AgentContext) -> None:
        pass


class MouseionOmp(MouseionAgent, OmpPrint):
    HOME_DIRS = (AGENT_DIR, "$HOME/.omp/logs")
    INSTALL_RECORD = "omp --version; sha256sum $(command -v omp)"
    RUN_MARK = "omp -p"
