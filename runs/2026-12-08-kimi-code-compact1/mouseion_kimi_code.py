"""Mouseion's Harbor wrapper for Kimi Code 2.2.0 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `KimiCode` adapter (harbor/agents/installed/kimi_code.py: Node 22 through nvm, `npm install
--global --prefix "$HOME/.local" @moonshot-ai/kimi-code@<version>`, then `kimi --prompt "$task" --output-format
stream-json </dev/null`, with KIMI_MODEL_PROVIDER_TYPE=openai, KIMI_MODEL_BASE_URL, KIMI_MODEL_API_KEY,
KIMI_MODEL_NAME, KIMI_CODE_HOME=/logs/agent/.kimi-code, KIMI_DISABLE_TELEMETRY=true, KIMI_CODE_NO_AUTO_UPDATE=true,
NO_COLOR=true) as shipped, through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/kimi-code-versions/harbor.md):
1. One recording id per trial: `__TRIAL__` in the base URL (it reaches Kimi as KIMI_MODEL_BASE_URL in the run's
   environment, which the mixin rewrites) becomes the trial's folder name.
2. **Effort high, as the board set it:** before `kimi` starts, the run command first writes
   `$KIMI_CODE_HOME/config.toml` = `[thinking]\\nenabled = true\\neffort = "high"\\n` (the board's `HFKimiCode`
   does the same). Harbor's adapter has no effort option (its capabilities lack `reasoning_effort`), and the
   environment alone (KIMI_MODEL_THINKING_EFFORT) doesn't enable thinking: the first request then carries no
   `reasoning_effort` and later ones "medium" (checked offline against Kimi's own code). With the file every
   request carries `reasoning_effort: "high"`.
3. **Dependencies frozen:** the npm install gets `--before=2026-11-26T00:00:00Z`, so Kimi's two runtime
   dependencies (`ws ^8.18.0`, `qrcode ^1.5.4`, resolved by npm at install time; neither touches the model wire) and
   theirs resolve as of the research's date (the user's decision 11: everything pinned). The package itself is
   pinned by `--ak version=2.2.0`.
4. After the run, `node --version`, `kimi --version` and `npm ls --all` of the install go to
   /logs/agent/install.txt. Kimi's home needs nothing: the adapter already puts KIMI_CODE_HOME (sessions with each
   agent's wire.jsonl, config.toml, a downloaded `rg`) under /logs/agent/.

Unchanged on purpose: the window and output limit as shipped (KIMI_MODEL_MAX_CONTEXT_SIZE unset: Kimi assumes
262,144 and compacts at 212,144; no max_tokens on main requests); KIMI_MODEL_CAPABILITIES unset (image_in,thinking:
26 tools, ReadMediaFile included); telemetry and auto-update off as Harbor sets them. No POST_EXIT_WAIT: Kimi sends
nothing after its last reply (no title, no summary; subagents finish inside the turn).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_kimi_code:MouseionKimiCode -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=2.2.0 ...
"""
from __future__ import annotations

from harbor.agents.installed.kimi_code import KimiCode

from mouseion_base import MouseionAgent

_INSTALL = 'npm install --global --prefix "$HOME/.local" @moonshot-ai/kimi-code@'
_BEFORE = "--before=2026-11-26T00:00:00Z"
_RUN = "--output-format stream-json"
_CONFIG = (
    'mkdir -p "$KIMI_CODE_HOME" && '
    "printf '[thinking]\\nenabled = true\\neffort = \"high\"\\n' > \"$KIMI_CODE_HOME/config.toml\"; "
)


class MouseionKimiCode(MouseionAgent, KimiCode):
    HOME_DIRS = ()
    INSTALL_RECORD = (
        'if [ -s "$HOME/.nvm/nvm.sh" ]; then . "$HOME/.nvm/nvm.sh"; fi; export PATH="$HOME/.local/bin:$PATH"; '
        'node --version; kimi --version; npm ls --global --prefix "$HOME/.local" --all'
    )
    RUN_MARK = _RUN

    def edit_command(self, command: str) -> str:
        if _INSTALL in command:
            command = command.replace(_INSTALL, f'npm install --global --prefix "$HOME/.local" {_BEFORE} @moonshot-ai/kimi-code@')
        if _RUN in command and "kimi " in command:
            command = _CONFIG + command
        return command
