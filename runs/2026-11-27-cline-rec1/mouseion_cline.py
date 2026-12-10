"""Mouseion's Harbor wrapper for Cline CLI 3.0.75 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `ClineCli` adapter (harbor/agents/installed/cline/cline.py, sha256 af4fe356…7ed2: Node 22 via nvm,
`npm install -g cline@<cline_version>`; `globalState.json`; `cline -P <provider> -k "$API_KEY" -m "$MODELID" --json
--yolo --thinking high -- <task> < /dev/null | tee /logs/agent/cline.txt` with `PROVIDER`, `API_KEY`, `MODELID`,
`CLINE_WRITE_PROMPT_ARTIFACTS=1`, `CLINE_PROMPT_ARTIFACT_DIR=/logs/agent`; the newest session copied to
/logs/agent/sessions/), through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/cline-versions/harbor.md; the user's decisions 11 and 21, docs/overnight-2026-11-26.md item 21):
1. **Provider `openai-compatible`, base URL through `cline auth`.** Harbor passes `-P openai` (from
   `openai/kit.glm-5.3-flash`), which in Cline 3.x is OpenAI's Responses API at api.openai.com, and the adapter refuses
   `--base-url` (`base_url_destination_names={"default": None}`). So the setup command, after Harbor's own, runs
   `cline auth -p openai-compatible -k "$API_KEY" -m "$MODELID" -b http://192.0.2.1:8788/r/<trial>/v1` (writes
   `~/.cline/data/settings/providers.json`, sends nothing), and the run command says `-P openai-compatible`
   (`PROVIDER=openai-compatible` too); the run keeps the stored base URL. Chat Completions, no translation in the
   proxy. The base URL is this module's BASE_URL; the mixin puts the trial name in for `__TRIAL__`.
2. **Pinned 3.0.75** (`--ak cline_version=3.0.75`, required: Harbor installs `cline@nightly` otherwise), and no
   fallback: Harbor's install builds `main` from GitHub with Bun when `cline --version` fails; here the install fails
   instead. After the install the platform binary must have sha256 f63e3073…58fe (`@cline/cli-linux-x64@3.0.75`, the
   one the static check ran).
3. **`CLINE_NO_AUTO_UPDATE=1`** in both commands' environment (the user's decision 11): the npm-installed CLI checks
   registry.npmjs.org at start and runs `npm update -g cline` after the run otherwise. **Telemetry off** (decision 11):
   `~/.cline/data/settings/global-settings.json` = `{"telemetryOptOut": true}` (core's global settings), written before
   `cline auth`: the OpenTelemetry export to otel.cline.bot stops; the feature-flag fetch from data.cline.bot stays.
   No model bytes change (checked offline: s1, s2, s3 with and without it, identical requests).
4. **Effort:** Harbor's own option, `--ak reasoning_effort=high` → `--thinking high` → `"reasoning_effort":"high"`
   (required here).
5. After the run: `cline --version`, `npm ls -g cline`, the SDK packages and the binary's sha256 → /logs/agent/install.txt;
   `~/.cline/data/{sessions,db,logs,globalState.json,settings/global-settings.json}` → /logs/agent/home.tgz. Not `settings/providers.json`: it holds
   the proxy key (`apiKey`); install.txt gets a copy with the key removed.

Unchanged on purpose: Harbor's command, flags and environment otherwise (`--json --yolo`, no `-t`, no
`--max-consecutive-mistakes`: Cline's default 3 holds), its globalState.json and cleanup, the feature-flag fetch
(data.cline.bot, outside the proxy, no setting). Cline sends nothing after its last reply (the run ends in the turn that calls submit_and_exit, or at the
mistake limit or the loop guard), so there is no POST_EXIT_WAIT.

Use: PYTHONPATH=<this folder> OPENAI_API_KEY=$MOUSEION_PROXY_KEY harbor run -a mouseion_cline:MouseionCline
     -m openai/kit.glm-5.3-flash --ak cline_version=3.0.75 --ak reasoning_effort=high ...   (no --base-url)
"""
from __future__ import annotations

import shlex
from typing import Any

from harbor.agents.installed.cline.cline import ClineCli, ExecInput

from mouseion_base import MouseionAgent

VERSION = "3.0.75"
BASE_URL = "http://192.0.2.1:8788/r/__TRIAL__/v1"
GLOBAL_SETTINGS = '{"telemetryOptOut": true}'
BINARY_SHA256 = "f63e3073dcd3b5d045cca6a78a65250b9baecf7d599a1206276255a5fc4f58fe"
NVM = 'export NVM_DIR="$HOME/.nvm"; if [ -s "$NVM_DIR/nvm.sh" ]; then . "$NVM_DIR/nvm.sh"; nvm use 22 >/dev/null 2>&1 || true; fi'
_BINARY = 'bin="$(find "$(npm root -g)/cline" -path "*/@cline/cli-linux-x64/bin/cline" -type f | head -n 1)"'
_CHECK_BINARY = (
    f'{_BINARY}; sum=$(sha256sum "$bin" | cut -d" " -f1); echo "cline binary $bin sha256 $sum"; '
    f'[ "$sum" = "{BINARY_SHA256}" ] || {{ echo "Cline binary sha256 $sum, want {BINARY_SHA256}" >&2; exit 1; }}'
)


class MouseionCline(MouseionAgent, ClineCli):
    HOME_DIRS = ("$HOME/.cline/data/sessions", "$HOME/.cline/data/db", "$HOME/.cline/data/logs",
                 "$HOME/.cline/data/globalState.json", "$HOME/.cline/data/settings/global-settings.json")
    INSTALL_RECORD = (
        f"{NVM}; cline --version; npm ls -g cline; ls -l \"$(npm root -g)/cline/node_modules/@cline\"; "
        f'{_BINARY}; sha256sum "$bin"; '
        "sed -E 's/(\"apiKey\": *\")[^\"]*\"/\\1<removed>\"/' \"$HOME/.cline/data/settings/providers.json\""
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        want = {
            f"cline_version={VERSION}": self._cline_version == VERSION,
            "reasoning_effort=high (--thinking high)": self.options.thinking == "high",
            "model openai/kit.glm-5.3-flash": self.model_name == "openai/kit.glm-5.3-flash",
        }
        missing = [k for k, ok in want.items() if not ok]
        if missing:
            raise ValueError(f"MouseionCline needs record-cline.sh's settings; wrong: {', '.join(missing)}")

    def _build_npm_binary_install_command(self, package_spec: str) -> str:
        if package_spec != f"cline@{VERSION}":
            raise ValueError(f"MouseionCline installs cline@{VERSION} only, not {package_spec}")
        # Harbor's command without its source-build fallback, then the binary's sha256
        return f"npm install -g {package_spec} && sleep 0.5 && cline --version && {_CHECK_BINARY}"

    def create_run_agent_commands(self, instruction: str) -> list[ExecInput]:
        setup, run = super().create_run_agent_commands(instruction)
        env = {**(run.env or {}), "PROVIDER": "openai-compatible", "CLINE_NO_AUTO_UPDATE": "1"}
        auth = (f"mkdir -p ~/.cline/data/settings && echo {shlex.quote(GLOBAL_SETTINGS)} > ~/.cline/data/settings/global-settings.json; "
                f'{NVM}; cline auth -p openai-compatible -k "$API_KEY" -m "$MODELID" -b {shlex.quote(BASE_URL)}')
        marker = "cline -P openai -k "
        if run.command.count(marker) != 1:
            raise ValueError("MouseionCline: Harbor's run command doesn't hold `cline -P openai -k ` once")
        return [ExecInput(command=f"{setup.command} && {{ {auth}; }}", env=env),
                ExecInput(command=run.command.replace(marker, "cline -P openai-compatible -k "), env=env)]
