"""Mouseion's Harbor wrapper for MiniMax Code (mcode) 0.7.10 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `MCode` adapter (harbor/agents/installed/mcode.py: nvm 0.40.2 and `nvm install 22`, `npm install -g
@minimax-ai/code@<version>`; configure with `mcode provider remove/add` (custom provider `harbor-openai`, the base URL,
openai-completions, the key's variable), `sed` of defaultModel, `cp` to harbor-config.yaml and its `printf %s` append of
`agents.default.features.webSearch: false`; then `mcode exec --model custom_provider:harbor-openai/<model> --config
/tmp/harbor-mcode/harbor-config.yaml --permission full --output-format stream-json <task>`, MINIMAX_DATA_DIR=
/tmp/harbor-mcode) as shipped, through the shared mixin (mouseion_base.py), with these changes and nothing else:
1. One recording id per trial: `__TRIAL__` in the base URL (given to `mcode provider add --base-url`, which the mixin
   rewrites) becomes the trial's folder name.
2. **Effort high** (the user's decisions 11 and item 38: through the harness's own model settings): after Harbor's
   configure step, config-patch.awk (this folder) adds `thinking: {effortOptions: [low, medium, high], defaultEffort:
   high}` under the model in harbor-config.yaml, and mcode sends `reasoning_effort: "high"`. As Harbor ships it the
   model entry lists no levels, `--effort` is refused, and pi-ai's default `"medium"` goes out. The patch fails the
   trial (exit 1) if `provider add` wrote another layout.
3. **Telemetry off where a setting exists** (decision 11): the same patch sets `dataContribution.enabled: false`, and
   the run gets MCODE_DISABLE_TELEMETRY=1 and MCODE_DISABLE_EVAL_CAPTURE=1. Neither changes a model byte (research runs
   m8a/m8b). mcode's unauthenticated GETs to agent.minimax.cn at start and its runtime-metrics POSTs every few seconds
   have no setting and stay (item 38: no network rule).
4. **Everything pinned** (decision 11): Node 22.23.1 instead of nvm's newest 22.x (its version is in the OpenAI SDK's
   X-Stainless-Runtime-Version header; the static check ran on 22.23.1); the npm tarball is fetched with `npm pack`
   and installed only if its sha256 is the research's (40e783dd…f7fe); its dependencies resolve with
   `--before=2026-11-26T17:00:00Z`, as the research's lock did (install scripts on, as Harbor runs them:
   better-sqlite3's prebuilt binding and @vscode/ripgrep's binary are downloaded from GitHub).
5. After the run, /logs/agent/install.txt gets `node --version`, `mcode --version`, the tarball's sha256, `npm ls -g
   --all` and harbor-config.yaml with its apiKey line redacted; /logs/agent/home.tgz gets /tmp/harbor-mcode (sessions,
   snapshots, tool outputs, observability logs) without config.yaml and harbor-config.yaml, which hold the proxy key
   in plain text (`provider add` writes the key's value).

Unchanged on purpose: Harbor's webSearch line, which is valid YAML as Harbor runs it (the Python string has real
newlines), so web_search is not offered (19 tools; the research's "printf bug" came from transcribing the command into
a shell script; NOTES.md, correction 1); the window and output limit as shipped (200,000 / 16,384: compaction at
174,435 tokens); permission `full`, the data dir and the output format. No POST_EXIT_WAIT: mcode sends nothing to the
model endpoint after its last reply (metrics to MiniMax may still be in flight).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_minimax_code:MouseionMCode -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=0.7.10 ...
"""
from __future__ import annotations

import shlex
from pathlib import Path

from harbor.agents.installed.mcode import MCode

from mouseion_base import MouseionAgent

TGZ = "/tmp/minimax-ai-code-0.7.10.tgz"
TGZ_SHA256 = "40e783dd6ede61f03f1f7dd8c26cc8547b372ae7d8fa2592d685b10e7e72f7fe"
BEFORE = "--before=2026-11-26T17:00:00Z"
NODE = "22.23.1"
DATA = "/tmp/harbor-mcode"
RUNTIME = f"{DATA}/harbor-config.yaml"
AWK = (Path(__file__).resolve().parent / "config-patch.awk").read_text()

_NVM = "nvm install 22 && nvm alias default 22"
_INSTALL = "npm install -g @minimax-ai/code@0.7.10"
_CONFIGURE_END = f">> {RUNTIME}"
_RUN = "mcode exec"


def _patch(model: str) -> str:
    """The config patch, run after Harbor's configure step (fails loudly on another layout)."""
    return (f"{{ awk -v model={shlex.quote(model)} {shlex.quote(AWK)} {RUNTIME} > {RUNTIME}.tmp && mv {RUNTIME}.tmp {RUNTIME}; }}"
            f" || {{ rm -f {RUNTIME}.tmp; echo 'Mouseion: harbor-config.yaml has another layout; not patched' >&2; exit 1; }}")


class MouseionMCode(MouseionAgent, MCode):
    HOME_DIRS = (f"--exclude={DATA}/config.yaml", f"--exclude={RUNTIME}", DATA)
    INSTALL_RECORD = (
        ". ~/.nvm/nvm.sh; node --version; mcode --version; sha256sum " + TGZ + "; npm ls -g --all; "
        f"sed 's/^\\( *apiKey:\\).*/\\1 <redacted>/' {RUNTIME}"
    )
    RUN_MARK = _RUN

    def edit_command(self, command: str) -> str:
        if _INSTALL in command:
            command = command.replace(_NVM, f"nvm install {NODE} && nvm alias default {NODE}")
            command = command.replace(_INSTALL, (
                f"(cd /tmp && npm pack @minimax-ai/code@0.7.10 > /dev/null) && "
                f"echo '{TGZ_SHA256}  {TGZ}' | sha256sum -c - && npm install -g {BEFORE} {TGZ}"))
        elif "mcode provider add" in command and command.rstrip().endswith(_CONFIGURE_END):
            _, model_id = self._model_parts()
            command = f"{command} && {_patch(model_id)}"
        elif _RUN in command:
            command = command.replace(". ~/.nvm/nvm.sh; mcode exec",
                                      "export MCODE_DISABLE_TELEMETRY=1 MCODE_DISABLE_EVAL_CAPTURE=1; . ~/.nvm/nvm.sh; mcode exec")
        return command
