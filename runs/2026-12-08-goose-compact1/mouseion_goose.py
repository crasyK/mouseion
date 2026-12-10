"""Mouseion's Harbor wrapper for Goose 1.61.1 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `Goose` adapter (harbor/agents/installed/goose.py: `download_cli.sh | bash` from
github.com/block/goose; `~/.config/goose/config.yaml` with developer, todo and summon; `~/runtime-recipe.yaml`;
`goose run --recipe ~/runtime-recipe.yaml --output-format stream-json 2>&1 | stdbuf -oL tee /logs/agent/goose.txt`
with `OPENAI_HOST`, `OPENAI_API_KEY`, `GOOSE_MODEL`, `GOOSE_PROVIDER=openai`, `GOOSE_THINKING_EFFORT`, `XDG_*`),
through the shared mixin (mouseion_base.py), with these changes and nothing else (research/goose-versions/harbor.md;
harnesses/goose/1.61.1/NOTES.md; the user's decisions in docs/overnight-2026-11-26.md items 23–24 and decision 11):
1. One recording id per trial: `__TRIAL__` in the base URL becomes the trial's name (the mixin, in the command
   that writes the provider file and in the environment).
2. `OPENAI_HOST` without `/v1`: Goose appends `v1/chat/completions` to it, so Harbor's value (the base URL as
   given) makes it call `…/v1/v1/chat/completions` (research run g1).
3. Effort through a custom provider (the user's item 24): Goose sends `reasoning_effort` only for models its
   registry calls OpenAI reasoning models, so `GOOSE_THINKING_EFFORT` never reaches the wire for kit.glm-5.3-flash.
   The run command first writes `~/.config/goose/custom_providers/kit.json` = engine `openai`, `base_url` = the
   proxy without `/v1`, `api_key_env: KIT_API_KEY`, one model `kit.glm-5.3-flash` with `request_params:
   {"reasoning_effort": "high"}` and no `context_limit`; Goose runs with `GOOSE_PROVIDER=kit` and `KIT_API_KEY` = the
   proxy key. The bodies are the built-in provider's plus `"reasoning_effort":"high"` as the last member; prompt,
   tools, `max_tokens` (131,072), the `GET /v1/models` probe at start and the compaction point (225,000 tokens) are
   unchanged (harnesses/goose/1.61.1/checks/static_check.sh, variant `v-builtin`). Window as shipped (decision 11).
4. The binary pinned: instead of `download_cli.sh` (whose `stable` moves, and which Harbor fetches from the old
   `block/` repo), install the v1.61.1 release archive from github.com/aaif-goose/goose, checked by sha256
   (`f578c764…c4264b`), into `~/.local/bin/goose`; Harbor's system dependencies (curl, bzip2, libxcb, libgomp) as
   before. `--ak version=1.61.1` keeps Harbor's own version bookkeeping.
5. `GOOSE_TELEMETRY_OFF=1` (telemetry is opt-in and off anyway; no model byte changes: static check variant
   `v-telemetry`) and `GOOSE_DISABLE_KEYRING=true` at run time as at install (the secret is in the environment; the
   container has no keyring).
6. After the run: `goose --version` and the binary's sha256 → /logs/agent/install.txt; `~/.config/goose` (config,
   provider file: no key in it) → /logs/agent/home.tgz. Goose's sessions database is already in the logs
   (`XDG_DATA_HOME=/logs/agent/goose/xdg-data`).

Unchanged on purpose: Harbor's recipe and its instructions, the extensions in config.yaml, the command and the
stream-json output, `GOOSE_THINKING_EFFORT=high` (no effect, as checked). No POST_EXIT_WAIT: Goose sends nothing
after its last reply and exits right after it.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_goose:MouseionGoose -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=1.61.1 --ak reasoning_effort=high ...
"""
from __future__ import annotations

import json
import shlex
from typing import Any

from harbor.agents.installed.goose import Goose

from mouseion_base import MouseionAgent

VERSION = "1.61.1"
ARCHIVE_URL = f"https://github.com/aaif-goose/goose/releases/download/v{VERSION}/goose-x86_64-unknown-linux-gnu.tar.gz"
ARCHIVE_SHA256 = "f578c76447adf07f561201f1984318accc8f907f53e8bc07c350fe31b9c4264b"
MODEL = "kit.glm-5.3-flash"
RUN_MARK = "goose run --recipe"

_INSTALL = (
    "set -euo pipefail; mkdir -p \"$HOME/.local/bin\" /tmp/goose-dl; "
    f"curl -fsSL -o /tmp/goose-dl/goose.tar.gz {ARCHIVE_URL}; "
    "sum=$(sha256sum /tmp/goose-dl/goose.tar.gz | cut -d' ' -f1); echo \"goose archive sha256 $sum\"; "
    f"[ \"$sum\" = \"{ARCHIVE_SHA256}\" ] || {{ echo \"Goose archive sha256 $sum, want {ARCHIVE_SHA256}\" >&2; exit 1; }}; "
    "tar -xzf /tmp/goose-dl/goose.tar.gz -C /tmp/goose-dl; install -m 755 /tmp/goose-dl/goose \"$HOME/.local/bin/goose\"; "
    "rm -rf /tmp/goose-dl; export PATH=\"$HOME/.local/bin:$PATH\"; goose --version"
)


def provider_file(base_url: str) -> str:
    """The custom provider (the user's item 24), as checks/capture.py writes it for the static check."""
    return json.dumps({"name": "kit", "engine": "openai", "display_name": "KIT", "api_key_env": "KIT_API_KEY",
                       "base_url": base_url, "models": [{"name": MODEL, "request_params": {"reasoning_effort": "high"}}],
                       "supports_streaming": True}, indent=2) + "\n"


class MouseionGoose(MouseionAgent, Goose):
    HOME_DIRS = ("$HOME/.config/goose",)
    INSTALL_RECORD = 'export PATH="$HOME/.local/bin:$PATH"; goose --version; sha256sum "$HOME/.local/bin/goose"'
    RUN_MARK = RUN_MARK

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        want = {
            "version 1.61.1": self._version == VERSION,
            f"model openai/{MODEL}": self.model_name == f"openai/{MODEL}",
        }
        missing = [k for k, ok in want.items() if not ok]
        if missing:
            raise ValueError(f"MouseionGoose needs record-goose.sh's settings; wrong: {', '.join(missing)}")

    async def install(self, environment) -> None:
        await self.ensure_system_dependencies(environment, ("curl", "bzip2", "libxcb", "libgomp"))
        await self.exec_as_agent(environment, command=_INSTALL, env={"GOOSE_DISABLE_KEYRING": "true"})

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        if RUN_MARK in command and env is not None:
            env = dict(env)
            host = env.get("OPENAI_HOST", "").rstrip("/").removesuffix("/v1")
            key = env.get("OPENAI_API_KEY", "")
            if not host or not key:
                raise ValueError("MouseionGoose: Harbor gave no OPENAI_HOST / OPENAI_API_KEY")
            env.update({"OPENAI_HOST": host, "GOOSE_PROVIDER": "kit", "KIT_API_KEY": key,
                        "GOOSE_TELEMETRY_OFF": "1", "GOOSE_DISABLE_KEYRING": "true"})
            write = ("mkdir -p ~/.config/goose/custom_providers && printf '%s' "
                     f"{shlex.quote(provider_file(host))} > ~/.config/goose/custom_providers/kit.json && ")
            command = write + command
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)
