"""Mouseion's Harbor wrapper for Qwen Code 0.25.2 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `QwenCode` adapter (harbor/agents/installed/qwen_code.py: nvm's Node 22, `npm install -g
@qwen-code/qwen-code@<version>`, then `qwen --yolo --auth-type openai --model "$OPENAI_MODEL" --openai-api-key
"$OPENAI_API_KEY" --openai-base-url "$OPENAI_BASE_URL" --chat-recording --prompt=<task> | tee /logs/agent/qwen-code.txt`)
as shipped, through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/qwen-code-versions/harbor.md):

1. One recording id per trial: `__TRIAL__` in the base URL (it reaches Qwen as the env var OPENAI_BASE_URL, which
   the mixin rewrites) becomes the trial's folder name.
2. **The effort, as the board set it.** Harbor refuses `--effort` for this agent ("does not support
   reasoning_effort") and Qwen sends no `reasoning_effort` without settings. The wrapper hands the adapter a native
   config, so the adapter's own `_upload_settings` writes ~/.qwen/settings.json (json.dumps(indent=2), chmod 600):
   `model.generationConfig.samplingParams.reasoning_effort: "high"`, which Qwen spreads into every request body
   (main loop, compaction summary, memory-extraction agent). This is what the board's sample trial ran (the user's
   decision 11, plan-automation.md §4). The window and the output limit stay as shipped (Qwen assumes 200,000
   tokens and asks for 32,000; no `contextWindowSize`, no `samplingParams.max_tokens`).
3. **Telemetry off:** `privacy.usageStatisticsEnabled: false` in the same file (the user's rule: off where a setting
   exists, when it changes no model bytes). It stops Qwen's usage statistics to Aliyun RUM
   (gb4w8c3ygj-default-sea.rum.aliyuncs.com); checked offline: with and without it, Qwen's six requests of
   scenario s1 are byte-identical (harnesses/qwen-code/0.25.2/checks, NOTES.md).
4. After the run, what was installed goes to /logs/agent/install.txt (qwen's and Node's versions, `npm ls -g`, and
   the sha256 of the installed cli.js: 0.25.2's is bbd75859…c72c9f), and Qwen's whole home ($HOME/.qwen: settings
   as Qwen rewrote them, sessions, memory, the extraction cursor, spilled tool outputs) to /logs/agent/home.tgz. The
   adapter itself copies ~/.qwen/projects/ to /logs/agent/qwen-sessions/.

No POST_EXIT_WAIT: Qwen's last requests (the memory-extraction agent after the answer) run inside the `qwen`
process, which waits for them before it exits, so Harbor's command already contains every model request.

Unchanged on purpose: the model id `kit.glm-5.3-flash` from `-m openai/kit.glm-5.3-flash` (provider `openai`); the
models.dev catalog fetch at start (it doesn't know this model id, so it changes nothing); Node 22 from nvm as Harbor
installs it (recorded in install.txt; it only reaches the request headers).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_qwen_code:MouseionQwenCode -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=0.25.2 ...
(`--ak effort=<e>` sets another effort, `--ak effort=none` none; a config passed to Harbor replaces these settings.)
"""
from __future__ import annotations

from typing import Any

from harbor.agents.installed.qwen_code import QwenCode

from mouseion_base import MouseionAgent


def settings(effort: str | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if effort:
        out["model"] = {"generationConfig": {"samplingParams": {"reasoning_effort": effort}}}
    out["privacy"] = {"usageStatisticsEnabled": False}
    return out


class MouseionQwenCode(MouseionAgent, QwenCode):
    HOME_DIRS = ("$HOME/.qwen",)
    INSTALL_RECORD = (
        ". ~/.nvm/nvm.sh; qwen --version; node --version; npm ls -g @qwen-code/qwen-code; "
        'sha256sum "$(npm root -g)/@qwen-code/qwen-code/cli.js"'
    )
    RUN_MARK = "qwen --yolo "

    def __init__(self, *args: Any, effort: str | None = "high", **kwargs: Any) -> None:
        if kwargs.get("config") is None:
            kwargs["config"] = settings(None if effort in (None, "", "none") else effort)
        super().__init__(*args, **kwargs)
