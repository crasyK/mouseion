"""Mouseion's Harbor wrapper for MiMo Code 0.1.17 (recording run 1, prepared 2026-11-30).

Subclasses Harbor 0.27.0's own `mimo` adapter (harbor/agents/installed/mimo.py: Xiaomi's install script, the provider
config written to ~/.config/mimocode/mimocode.json by build_opencode_provider_config plus the `mimo_config` overlay,
`mimo --model=<p/m> run --format=json [--variant V] --thinking --dangerously-skip-permissions -- <task> 2>&1 </dev/null
| stdbuf -oL tee /logs/agent/mimo.txt` with MIMOCODE_FAKE_VCS=git and XDG_DATA_HOME/XDG_STATE_HOME under
/logs/agent/mimo/, error events → NonZeroAgentExitCodeError) through the shared mixin (mouseion_base.py), with these
changes and nothing else (research/mimo-code-versions/harbor.md; the user's decisions, docs/overnight-2026-11-26.md
item 22):
1. **Install pinned, from GitHub:** Harbor's adapter pipes https://mimo.xiaomi.com/install into bash, which installs
   whatever Xiaomi's FDS server (Beijing; it didn't answer from here) calls "latest" that day; `version` isn't passed.
   The wrapper downloads the release asset
   https://github.com/XiaomiMiMo/MiMo-Code/releases/download/v0.1.17/mimocode-linux-x64.tar.gz, checks the archive's
   sha256 (0e08c70e…52b0) and the binary's (b8967935…e3e4, the binary the static check ran), and puts `mimo` where the
   script would ($HOME/.mimocode/bin). A musl image or a CPU without AVX2 would need another asset: the install then
   fails loudly rather than run a different build.
2. **Effort:** Harbor's `variant` option (`--ak variant=high` → `--variant high`, required here) and this wrapper's
   `mimo_config` overlay `provider.kit.models.kit.glm-5.3-flash.variants.high.reasoningEffort: "high"`, merged under
   any `--ak mimo_config`. MiMo offers only the effort levels models.dev declares, none for a model it doesn't know, so
   `--variant high` alone does nothing; with the overlay every main request carries `"reasoning_effort":"high"`, and
   the title and the checkpoint writer none (`--ak reasoning_effort` is refused by the adapter).
3. **Analytics off** (decision 22): `MIMOCODE_ENABLE_ANALYSIS=false` in the run's environment: no posts to
   tracking.miui.com (session id, model id, token counts, tool names after every model call, tool call and agent
   request). The model requests are byte-identical either way (checked offline, scenario s11-analytics).
4. After the run: `mimo --version` and the binary's sha256 → /logs/agent/install.txt; ~/.config/mimocode (its
   mimocode.json holds `{env:…}`, never the key) and ~/.cache/mimocode → /logs/agent/home.tgz. MiMo's session database,
   memory files (checkpoint.md, MEMORY.md), built-in skills and logs are already under /logs/agent/mimo/.

Not changed: the provider id is the record script's (`-m kit/kit.glm-5.3-flash`: `openai/…` makes MiMo call
`sdk.responses()` on the openai-compatible package and die before its first request, decision 22), the config Harbor
writes (provider `kit`, base URL with `__TRIAL__` filled by the mixin, key `{env:OPENAI_API_KEY}`, npm
@ai-sdk/openai-compatible, no `limit`: MiMo assumes a 1,000,000 window and writes a checkpoint every 45,000 tokens,
as shipped, decision 22), the command, MIMOCODE_FAKE_VCS, the ATIF conversion and the error check. models.dev's catalog
fetch stays as shipped (provider `kit` isn't in it). No POST_EXIT_WAIT: the title goes out first, and `mimo run`
waits for a checkpoint writer in flight before it exits (research scenario Fms6-checkpoint).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_mimo:MouseionMimo -m kit/kit.glm-5.3-flash
     --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --api-format openai_chat_completions --ak variant=high ...
"""
from __future__ import annotations

import copy
from typing import Any

from harbor.agents.installed.mimo import MiMo

from mouseion_base import MouseionAgent

VERSION = "0.1.17"
MODEL = "kit.glm-5.3-flash"
ASSET = f"https://github.com/XiaomiMiMo/MiMo-Code/releases/download/v{VERSION}/mimocode-linux-x64.tar.gz"
ASSET_SHA256 = "0e08c70e20a67995f0da7ed32af28a8f3621e7269213db6f29fd26cb64cd52b0"
BINARY_SHA256 = "b896793575de00328f636440bfc06c5c8067bdd713410afca8c3de165e3dd3e4"
OVERLAY = {"provider": {"kit": {"models": {MODEL: {"variants": {"high": {"reasoningEffort": "high"}}}}}}}
_PATH = 'export PATH="$HOME/.mimocode/bin:$PATH"'
INSTALL = (
    "set -euo pipefail; d=$(mktemp -d); "
    f'curl -fsSL -o "$d/mimo.tar.gz" {ASSET}; '
    f'echo "{ASSET_SHA256}  $d/mimo.tar.gz" | sha256sum -c -; '
    'mkdir -p "$HOME/.mimocode/bin"; tar -xzf "$d/mimo.tar.gz" -C "$HOME/.mimocode/bin" mimo; rm -rf "$d"; '
    f'echo "{BINARY_SHA256}  $HOME/.mimocode/bin/mimo" | sha256sum -c -; '
    f"{_PATH} && mimo --version"
)


class MouseionMimo(MouseionAgent, MiMo):
    HOME_DIRS = ("$HOME/.config/mimocode", "$HOME/.cache/mimocode")
    INSTALL_RECORD = f'{_PATH}; mimo --version; sha256sum "$HOME/.mimocode/bin/mimo"'
    RUN_MARK = " run --format=json "

    def __init__(self, *args: Any, mimo_config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        config = self._deep_merge(copy.deepcopy(OVERLAY), copy.deepcopy(mimo_config or {}))
        super().__init__(*args, mimo_config=config, **kwargs)
        if self.options.variant != "high":
            raise ValueError("MouseionMimo records with effort high: pass --ak variant=high")

    async def install(self, environment) -> None:  # change 1
        await self.ensure_system_dependencies(environment, ("curl",))
        await self.exec_as_agent(environment, command=INSTALL)

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        if env is not None and self.RUN_MARK in command:  # change 3
            env = {**env, "MIMOCODE_ENABLE_ANALYSIS": "false"}
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)
