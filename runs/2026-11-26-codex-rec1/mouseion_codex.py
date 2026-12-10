"""Mouseion's Harbor wrapper for Codex 0.162.1 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `Codex` adapter (harbor/agents/installed/codex.py: `npm install -g @openai/codex@<version>`, under
nvm's Node 22 on glibc images; `CODEX_HOME=/installed-agent/codex-home`; `codex exec
--dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model kit.glm-5.3-flash --json --enable
unified_exec -c model_reasoning_effort=high -- <task>`), through the shared mixin (mouseion_base.py), with these
changes and nothing else (research/codex-versions/harbor.md; harnesses/codex/0.162.1/NOTES.md):
1. One recording id per trial. Harbor writes the base URL into $CODEX_HOME/config.toml in Python
   (`_upload_effective_config`), which the mixin's command rewrite doesn't reach: `_build_effective_config` passes
   it through `trial_url`. `OPENAI_BASE_URL` in the run's environment is covered by the mixin.
2. The board's settings, the user's decision (plan-automation.md §4 decision 11), given as Harbor's own `config`
   option (`--ak config=<JSON>` in record-codex.sh) and checked here: a custom provider `mouseion` with
   `wire_api = "responses"` and `env_key = "OPENAI_API_KEY"`, `web_search = "disabled"`, `features.multi_agent =
   false`. With them Codex talks HTTP only (no Responses WebSocket), sends 7 plain functions, and compacts locally.
   No model catalog: Codex keeps its fallback metadata (272,000-token window, compaction at 244,800), as shipped.
3. Telemetry off where a setting exists and the model's bytes don't change: `analytics.enabled = false` (also in the
   config). It stops the OTLP metrics export to ab.chatgpt.com; the only request change is `"analytics_enabled":
   false` inside `client_metadata`, which the proxy never forwards (checked offline: input, tools and reasoning
   identical with and without).
4. The binary pinned: after Harbor's install, the native binary npm unpacked (`@openai/codex-linux-x64`, i.e.
   `@openai/codex@0.162.1-linux-x64`, `vendor/x86_64-unknown-linux-musl/bin/codex`) must have sha256
   628e35487d888a28f0427fc37501da529dd3d81fcbad7a2c3421c1e8670d92e1, else the trial's setup fails.
5. After the run: `codex --version`, `npm ls -g`, the binary's path and sha256 go to /logs/agent/install.txt. Harbor
   deletes $CODEX_HOME in its own `finally`, before the mixin saves anything, so the run command itself copies
   `config.toml` and `installation_id` to /logs/agent/codex-home/ when Codex exits (keeping Codex's exit status).
   Nothing else of the home is kept: its shell snapshot and logs can hold the environment (the proxy key). Harbor
   copies the rollouts to /logs/agent/sessions itself.

Unchanged on purpose: Harbor's command and flags; effort as Harbor sets it (`--ak reasoning_effort=high` →
`-c model_reasoning_effort=high` → `reasoning.effort: "high"` on the wire); the curated-plugin sync at start
(github.com, chatgpt.com: fetched live, as shipped); Codex sends nothing after its last reply, so there is no
POST_EXIT_WAIT beyond the copy above.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_codex:MouseionCodex -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --ak version=0.162.1
     --ak reasoning_effort=high --ak config='<the board config, record-codex.sh>' ...
"""
from __future__ import annotations

from typing import Any

from harbor.agents.installed.codex import Codex

from mouseion_base import PLACEHOLDER, MouseionAgent

BINARY_SHA256 = "628e35487d888a28f0427fc37501da529dd3d81fcbad7a2c3421c1e8670d92e1"
_NVM = "if [ -s ~/.nvm/nvm.sh ]; then . ~/.nvm/nvm.sh; fi; "
_FIND_BINARY = (
    _NVM + 'root=$(npm root -g); '
    'bin=$(find "$root/@openai" -path "*/vendor/x86_64-unknown-linux-musl/bin/codex" -type f 2>/dev/null | head -1); '
)
_CHECK_BINARY = (
    _FIND_BINARY
    + '[ -n "$bin" ] || { echo "no Codex binary under $root/@openai" >&2; exit 1; }; '
    + 'sum=$(sha256sum "$bin" | cut -d" " -f1); echo "codex binary $bin sha256 $sum"; '
    + f'[ "$sum" = "{BINARY_SHA256}" ] || {{ echo "Codex binary sha256 $sum, want {BINARY_SHA256}" >&2; exit 1; }}'
)


def _replace(value: Any, fn) -> Any:
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, dict):
        return {k: _replace(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, fn) for v in value]
    return value


class MouseionCodex(MouseionAgent, Codex):
    HOME_DIRS = ()
    INSTALL_RECORD = (
        _NVM + "codex --version; npm ls -g @openai/codex; " + _FIND_BINARY
        + 'echo "binary: $bin"; sha256sum "$bin"'
    )
    RUN_MARK = "codex exec "
    POST_EXIT_WAIT = (
        'rc=$?; mkdir -p /logs/agent/codex-home && '
        'cp "$CODEX_HOME/config.toml" "$CODEX_HOME/installation_id" /logs/agent/codex-home/ 2>/dev/null; exit $rc'
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        c = self._base_config
        entry = (c.get("model_providers") or {}).get(c.get("model_provider", ""), {})
        want = {
            "model_provider": c.get("model_provider") == "mouseion",
            "wire_api": entry.get("wire_api") == "responses",
            "env_key": entry.get("env_key") == "OPENAI_API_KEY",
            "web_search": c.get("web_search") == "disabled",
            "multi_agent": (c.get("features") or {}).get("multi_agent") is False,
            "analytics": (c.get("analytics") or {}).get("enabled") is False,
            "no catalog": "model_catalog_json" not in c and "model_context_window" not in c,
        }
        missing = [k for k, ok in want.items() if not ok]
        if missing:
            raise ValueError(f"MouseionCodex needs the board's config (--ak config=…); not set: {', '.join(missing)}")

    def _build_effective_config(self, openai_base_url: str | None = None) -> dict[str, Any]:
        url = self.trial_url(openai_base_url) if openai_base_url else openai_base_url
        config = super()._build_effective_config(url)
        return _replace(config, lambda s: self.trial_url(s) if PLACEHOLDER in s else s)

    async def install(self, environment) -> None:
        await super().install(environment)
        await self.exec_as_agent(environment, command=_CHECK_BINARY)
