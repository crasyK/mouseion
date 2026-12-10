"""Mouseion's Harbor wrapper for Prime Agent 0.10.5 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0 has no Prime Agent adapter, so this is our own installed agent (`PrimeAgentPrint`, on Harbor's
`BaseInstalledAgent`, as mouseion_dsh.py does) behind the shared mixin (mouseion_base.py). Harbor's `Pi` adapter
(Prime Agent keeps pi's CLI shape and models.json) was the research's first idea (research/prime-agent-versions/
harbor.md); it is not the base: its run adds pi's own config directory variable and a max-turns extension that Prime
doesn't read, and its install is npm's. What the wrapper does, and why (the user's decisions 11 and 25,
docs/overnight-2026-11-26.md items 23 and 25):

1. **Install from the GitHub release, pinned:** `prime-agent-0.10.5-linux-x64.tar.gz` from
   github.com/PrimeIntellect-ai/prime-agent/releases/download/v0.10.5/, checked against sha256 b9f653f4…94f3b3 (the
   archive the static check ran), then the archive's own installer, `install.sh --archive <file>`: the launcher at
   ~/.local/bin/prime-agent, the payload at ~/.local/share/prime-agent/ (the bundled skills' paths in the prompt), uv
   at ~/.local/bin, and **the Python kernel pre-warmed at install time** (`prime-agent --prime-agent-bootstrap`:
   Python 3.11, the kernel venv at ~/.prime/agent/kernel-venv, ~300 MB from PyPI; decision 25), not per trial. The
   install then checks the executable's sha256 (610d957b…2464da3), runs the binary's own pre-warm once more if the
   installer's failed (it degrades to a warning; offline in the research jail it did), and fails the setup if there is
   still no kernel venv: a trial never bootstraps it inside its own time. Needs glibc (the linux-x64 build) and curl.
2. **The endpoint:** ~/.prime/agent/models.json in pi's schema, as the static check wrote it: provider `kit`,
   `api: openai-completions`, `baseUrl` = `--base-url` (`__TRIAL__` filled by the mixin), `apiKey:
   "MOUSEION_PROXY_KEY"` (the name of the environment variable that holds the key, `--api-key-name`), one model
   `kit.glm-5.3-flash` with `reasoning: true`, `contextWindow: 200000`, `maxTokens: 16384` (the values of pi's
   recordings; Prime has no catalog entry for KIT's model). No `compat`: the system prompt goes as `developer`, as
   shipped (decision 25; KIT accepts it, item 28). The window decides Prime's post-run compaction threshold (167,232).
3. **Effort:** `--thinking high` → `"reasoning_effort":"high"` on every agent turn (Prime's own setting; decision 11's
   "effort through its own model settings"). The side requests (summary, refine review, /refine) carry none, as
   shipped.
4. **Command:** `prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking high '<task>'
   </dev/null` in /app, stdout (Prime's JSON events) to /logs/agent/prime-agent.jsonl, stderr to
   /logs/agent/prime-agent-stderr.txt. The default session directory (~/.prime/agent/sessions: its path, with the
   session id, is in the system prompt) and no other flag: the prompt is what a default install sends.
5. **Environment:** `MOUSEION_PROXY_KEY` (the key) and `DO_NOT_TRACK=1`: telemetry off (decision 25), which the static
   check showed leaves the model's bytes unchanged (s1-basic with and without it).
6. **After the run (POST_EXIT_WAIT, condition-based):** Prime makes its post-run requests (compaction summary, refine
   review, /refine) inside the process before it exits (static check s6, s7, s12: all recorded, then exit 0), and
   waits for live background `bash()` commands before it ends. The wait runs after `prime-agent` exits and returns
   as soon as no Prime process (the CLI, its kernel) is left, at most 120 s, so nothing of Prime's is still talking
   to the proxy when Harbor tears the container down.
7. **What was installed and Prime's state:** `prime-agent --version`, the executable's sha256 and the kernel venv's
   packages → /logs/agent/install.txt; ~/.prime/agent's sessions, session artifacts (the session's local harness
   state), harness/ (global), models.json and settings → /logs/agent/home.tgz (not the 300 MB kernel venv).

Unchanged on purpose: no Harbor trajectory conversion (Prime's session JSONL is pi-lineage but its own format; the
proxy's recording is what Mouseion reads), the model id as KIT names it (`kit.glm-5.3-flash` matches none of Prime's
model-prompt rules, decision 25), no AGENTS.md handling (Prime reads one from /app and its parents if a task has it).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_prime_agent:MouseionPrimeAgent -m openai/kit.glm-5.3-flash
     --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --api-format openai_chat_completions ...
"""
from __future__ import annotations

import json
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

VERSION = "0.10.5"
ARCHIVE = f"prime-agent-{VERSION}-linux-x64.tar.gz"
ARCHIVE_URL = f"https://github.com/PrimeIntellect-ai/prime-agent/releases/download/v{VERSION}/{ARCHIVE}"
ARCHIVE_SHA256 = "b9f653f4c32e83a2270f0b52edea6a72c7bdbd1f7b5c3e64c55e75157094f3b3"
BINARY_SHA256 = "610d957b4d5e8ff198e3b73eab85f3865fd1fccaf3483b825e130f06b2464da3"
KEY_ENV = "MOUSEION_PROXY_KEY"
PROVIDER = "kit"
CONTEXT_WINDOW = 200000
MAX_TOKENS = 16384
THINKING = "high"
BIN = "$HOME/.local/bin/prime-agent"
PAYLOAD = "$HOME/.local/share/prime-agent"
MODELS_REMOTE = "/tmp/mouseion-prime-agent-models.json"


class PrimeAgentPrint(BaseInstalledAgent):
    """Prime Agent's print mode as an installed agent (Harbor has none); MouseionPrimeAgent adds the mixin."""

    capabilities = AgentCapabilities(base_url=True)
    MODEL_CONNECTION = ModelConnectionSpec(
        supported_api_formats=[ModelApiFormat.OPENAI_CHAT_COMPLETIONS],
        agent_provider_access=ProviderAccess(api_key_candidate_names=[KEY_ENV], base_url_candidate_names=[]),
        api_key_destination_names={"default": KEY_ENV},
        base_url_destination_names={"default": None},  # written into models.json, not into an environment variable
    )
    options_model = InstalledAgentOptions

    @staticmethod
    @override
    def name() -> str:
        return "mouseion-prime-agent"

    @override
    def get_version_command(self) -> str | None:
        return f"{BIN} --version"

    @override
    def parse_version(self, stdout: str) -> str:
        return stdout.strip().splitlines()[-1].strip()

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        await self.ensure_system_dependencies(environment, ("curl",))
        await self.exec_as_agent(environment, command=(
            "set -euo pipefail; d=$(mktemp -d); "
            f"curl -fsSL --retry 3 -o \"$d/{ARCHIVE}\" {ARCHIVE_URL}; "
            f"echo \"{ARCHIVE_SHA256}  $d/{ARCHIVE}\" | sha256sum -c -; "
            f"tar -xzf \"$d/{ARCHIVE}\" -C \"$d\" install.sh; "
            f"TERM=dumb sh \"$d/install.sh\" --archive \"$d/{ARCHIVE}\"; "
            f"sum=$(sha256sum \"{PAYLOAD}/prime-agent\" | cut -d' ' -f1); echo \"prime-agent sha256 $sum\"; "
            f"[ \"$sum\" = \"{BINARY_SHA256}\" ] || {{ echo \"prime-agent sha256 $sum, want {BINARY_SHA256}\" >&2; exit 1; }}; "
            f"test -x \"$HOME/.prime/agent/kernel-venv/bin/python\" || {BIN} --prime-agent-bootstrap; "
            f"test -x \"$HOME/.prime/agent/kernel-venv/bin/python\" || {{ echo 'the kernel was not pre-warmed' >&2; exit 1; }}; "
            f"{BIN} --version; rm -rf \"$d\""))

    def model_id(self) -> str:
        name = self.model_name or ""
        return name.split("/", 1)[1] if "/" in name else name

    def models_json(self) -> str:
        base = self.model_connection.execution_base_url
        if not base:
            raise ValueError("mouseion-prime-agent needs --base-url (the proxy's http://<host>:8788/r/__TRIAL__/v1)")
        model = self.model_id()
        doc = {"providers": {PROVIDER: {"baseUrl": self.trial_url(base), "api": "openai-completions", "apiKey": KEY_ENV,
               "models": [{"id": model, "name": model, "reasoning": True, "contextWindow": CONTEXT_WINDOW,
                           "maxTokens": MAX_TOKENS}]}}}
        return json.dumps(doc, indent=2) + "\n"

    @override
    @with_prompt_template
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        await self._upload_config_text(environment, content=self.models_json(), remote_path=MODELS_REMOTE,
                                       filename="models.json")
        key = self.model_connection.api_key or ""
        logs = self.environment_logs_dir
        await self.exec_as_agent(environment, env={KEY_ENV: key, "DO_NOT_TRACK": "1"}, command=(
            f"mkdir -p \"$HOME/.prime/agent\" && cp {MODELS_REMOTE} \"$HOME/.prime/agent/models.json\" && "
            f"{BIN} -p --mode json --provider {PROVIDER} --model {shlex.quote(self.model_id())} --thinking {THINKING} "
            f"{shlex.quote(instruction)} </dev/null 2>{logs}/prime-agent-stderr.txt | "
            f"stdbuf -oL tee {logs}/prime-agent.jsonl"))

    @override
    def populate_context_post_run(self, context: AgentContext) -> None:
        pass


class MouseionPrimeAgent(MouseionAgent, PrimeAgentPrint):
    HOME_DIRS = ("$HOME/.prime/agent/sessions", "$HOME/.prime/agent/session-artifacts", "$HOME/.prime/agent/harness",
                 "$HOME/.prime/agent/models.json", "$HOME/.prime/agent/settings.json")
    INSTALL_RECORD = (f"{BIN} --version; sha256sum {PAYLOAD}/prime-agent; "
                      "$HOME/.local/bin/uv pip list --python $HOME/.prime/agent/kernel-venv/bin/python")
    RUN_MARK = " -p --mode json "
    # change 6: until no Prime process is left (the CLI, its kernel), at most 120 s
    # (`pgrep -x` matches the process name, not this shell's command line; `[v]` keeps the pattern from matching itself)
    POST_EXIT_WAIT = ("command -v pgrep >/dev/null && for i in $(seq 1 120); do pgrep -x prime-agent >/dev/null || "
                      "pgrep -f 'kernel-ven[v]/bin/python' >/dev/null || break; sleep 1; done; true")
