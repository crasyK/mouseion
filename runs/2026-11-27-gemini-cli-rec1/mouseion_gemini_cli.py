"""Mouseion's Harbor wrapper for Gemini CLI 0.71.1 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `GeminiCli` adapter (harbor/agents/installed/gemini_cli.py: Node 22 through nvm, `npm install -g
@google/gemini-cli@<version>`, ~/.gemini/settings.json with `security.auth.selectedType: "gemini-api-key"`, the effort
alias `runtime-<model>-<effort>` and `experimental.skills: true`, then `gemini --yolo --model=<alias> --prompt=<task>
2>&1 </dev/null | stdbuf -oL tee /logs/agent/gemini-cli.txt` with GEMINI_CLI_TRUST_WORKSPACE=true, GEMINI_API_KEY and
GOOGLE_GEMINI_BASE_URL) as shipped, through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/gemini-cli-versions/harbor.md; harnesses/gemini-cli/0.71.1/NOTES.md):
1. One recording id per trial: `__TRIAL__` in the base URL (it reaches Gemini CLI as GOOGLE_GEMINI_BASE_URL in the
   run's environment, which the mixin rewrites) becomes the trial's folder name. Gemini CLI appends
   `/v1beta/models/<model>:streamGenerateContent?alt=sse`; the proxy routes `/r/<id>/v1/v1beta/...`.
2. **Effort high on every request:** settings.json also gets an alias named after the resolved model
   (`kit.glm-5.3-flash`) with the same config as Harbor's alias. Harbor's alias reaches only the first request:
   Gemini CLI keys later turns on the resolved model (GeminiClient.processTurn), which without this falls back to
   `chat-base` (temperature 1, topP 0.95, topK 64, no thinkingLevel). Checked offline against Gemini CLI's own code
   (the static check's s1-harbor vs s1-basic). The user's decision 11: high effort set through the harness's own
   settings where Harbor's option doesn't reach the wire.
3. **Telemetry off** (decision 11): settings.json `privacy.usageStatisticsEnabled: false`. No body byte changes
   (checked offline): Clearcut's batches to play.googleapis.com stop, and the model requests lose their
   `x-gemini-api-privileged-user-id` header (a random per-install UUID).
4. **Pinned** (decision 11): Node 22.23.1 instead of nvm's latest 22.x (the Node version is in two skill paths of the
   system prompt and in a header), and the package from `npm pack @google/gemini-cli@0.71.1`, installed only if its
   sha256 is the researched one (3381cebd…98bc). The package bundles all its dependencies.
5. After the run, `node --version`, `gemini --version`, the bundle's sha256 and `npm ls -g` go to
   /logs/agent/install.txt; `$HOME/.gemini` (sessions, installation_id, tool-outputs with the masked and truncated
   outputs, projects.json) goes to /logs/agent/home.tgz.

Unchanged on purpose: the window as shipped (Gemini CLI assumes 1,048,576 tokens for an unknown model: its compression
at 524,288 can't fire through KIT); the side calls that name Gemini models (the LLM loop check from turn 30,
compression, google_web_search, web_fetch) stay as shipped and fail at KIT (decision 11); web tools on, no sandbox, no
MCP servers, no extra skills. No POST_EXIT_WAIT: Gemini CLI sends nothing after its last reply.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_gemini_cli:MouseionGeminiCli -m gemini/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format google_generate_content
     --ak version=0.71.1 --ak reasoning_effort=high ...
"""
from __future__ import annotations

from typing import Any

from harbor.agents.installed.gemini_cli import GeminiCli

from mouseion_base import MouseionAgent

NODE = "22.23.1"
TGZ_SHA256 = "3381cebd8a58b43ab161fd9302d5b1f097ab2eb010278176e8afd3533d1c98bc"
_NVM = "nvm install 22 && nvm alias default 22"
_INSTALL = "npm install -g @google/gemini-cli@0.71.1"
_PINNED_INSTALL = (
    'cd "$(mktemp -d)" && npm pack @google/gemini-cli@0.71.1 && '
    f'echo "{TGZ_SHA256}  google-gemini-cli-0.71.1.tgz" | sha256sum -c - && '
    "npm install -g ./google-gemini-cli-0.71.1.tgz"
)


class MouseionGeminiCli(MouseionAgent, GeminiCli):
    HOME_DIRS = ("$HOME/.gemini",)
    INSTALL_RECORD = (
        'if [ -s ~/.nvm/nvm.sh ]; then . ~/.nvm/nvm.sh; fi; node --version; gemini --version; '
        'sha256sum "$(npm root -g)/@google/gemini-cli/bundle/gemini.js"; npm ls -g --all'
    )

    def edit_command(self, command: str) -> str:
        if _NVM in command:
            command = command.replace(_NVM, f"nvm install {NODE} && nvm alias default {NODE}")
        if _INSTALL in command:
            command = command.replace(_INSTALL, _PINNED_INSTALL)
        return command

    def _build_settings_config(self, model: str | None = None, auth_type: str | None = None) -> tuple[dict[str, Any] | None, str | None]:
        config, alias = super()._build_settings_config(model, auth_type)
        if config is None:
            return config, alias
        if alias and model:
            aliases = config["modelConfigs"]["customAliases"]
            aliases[model] = {"modelConfig": dict(aliases[alias]["modelConfig"])}
        config["privacy"] = {"usageStatisticsEnabled": False}
        return config, alias
