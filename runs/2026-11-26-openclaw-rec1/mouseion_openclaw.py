"""Mouseion's Harbor wrapper for OpenClaw 2026.11.1 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `OpenClaw` adapter (harbor/agents/installed/openclaw.py: nvm 0.40.2, `nvm install 24`,
`npm install -g openclaw@<version>`; the merged config written by Harbor (Python, on the host) as
`/logs/agent/openclaw.upload.json`; `openclaw setup --baseline --workspace .` in the task directory; the config
copied to `~/.openclaw/openclaw.json`; then `openclaw agent --local --json [--thinking <level>] --agent main --model
openai/<model> --message <task> 2>&1 </dev/null | stdbuf -oL tee /logs/agent/openclaw.txt`, with OPENAI_API_KEY)
as shipped, through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/openclaw-versions/harbor.md; the user's decisions, plan-automation.md §4 decision 11):

1. **One recording id per trial.** The base URL reaches OpenClaw through the config file, which Harbor writes in
   Python (`models.providers.openai.baseUrl`), not through a command: `_build_full_openclaw_config` passes every
   string of the config through `trial_url`, so `__TRIAL__` becomes the trial's folder name. (OPENAI_BASE_URL in
   the environment, if Harbor forwards it, is rewritten by the mixin; OpenClaw reads the config's.)
2. **The model entry (the one exception to "windows as shipped", decision 11).** Harbor's entry is `{id, name}`, and
   with it OpenClaw refuses `--thinking high` ("Thinking level "high" is not supported for openai/kit.glm-5.3-flash.
   Use one of: off, ultra."). `_DEFAULT_CONFIG` (merged first, as Harbor's own defaults are) gives the entry
   `reasoning: true` and KIT's real limits: `contextWindow: 524288` (vLLM's `max_model_len`, from KIT's own error
   message, 2026-11-26) and `maxTokens: 131072` (KIT publishes no output cap: vLLM only rejects prompt + output >
   524,288; 131,072 is GLM-5.3's output limit and the board's value, and KIT accepted it). Nothing else of the board's
   entry: no `api` (OpenClaw sends Chat Completions to a custom base URL without it), no `compat` (its defaults for a
   custom endpoint are the board's values), no `input` (OpenClaw's default, text: 13 tools; the board's text+image
   gave 15). Harbor then adds `baseUrl` and `apiKey: "${OPENAI_API_KEY}"` as it does for any run.
3. **Effort:** `--ak reasoning_effort=high` (Harbor's option) → `--thinking high` → `reasoning_effort: "high"` on
   every request (checked offline against OpenClaw's own code).
4. **Dependencies frozen:** the npm install gets `--before=2026-11-26T00:00:00Z`, so OpenClaw's dependencies
   resolve as of the research's date (decision 11). The model-facing ones are exact pins in OpenClaw's
   package.json (openai 7.28.0, undici 8.12.2, @openclaw/ai 2026.11.1); the package itself is pinned by
   `--ak version=2026.11.1`.
5. After the run, `node --version`, `openclaw --version` and `npm ls -g --all` go to /logs/agent/install.txt, and
   OpenClaw's home (`~/.openclaw`: the SQLite state with the session transcript, the memory index, the shell
   snapshot) to /logs/agent/home.tgz. Harbor's own session-file copy finds nothing in 2026.11 (sessions live in
   SQLite).
6. **The config is copied into the container with `upload_file`.** Harbor writes `openclaw.upload.json` on the
   host and then `cp`s it from the `/logs/agent` bind mount. On this gaming PC the container did not see that
   new file (`cp: cannot stat`), so the smoke exited before any model request. Before that `cp`, the wrapper
   uploads the host file with Docker (`environment.upload_file`). The bytes of the config are unchanged.

Unchanged on purpose: `setup --baseline` writes AGENTS.md, SOUL.md, IDENTITY.md, USER.md, BOOTSTRAP.md and runs
`git init` in the task directory, and the prompt tells the model to follow BOOTSTRAP.md and commit its changes (the
user's decision: OpenClaw as Harbor ships it); `tools.deny: [message]` (Harbor's); no `--api-format` (Harbor adds no
`api` then, as shipped); `nvm use 24` as Harbor runs it (the board needed `--no-use` for a task with an .nvmrc; not
seen in our 10 tasks); the memory index's `POST /embeddings` (text-embedding-3-small) at session start goes to the
proxy and KIT answers 500, three attempts, as shipped (decision 11); telemetry is off by default in OpenClaw
(`telemetry.enabled` false), and offline OpenClaw contacted no host but the model endpoint. No POST_EXIT_WAIT:
`openclaw agent --local` skips post-turn work; nothing follows the last reply.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_openclaw:MouseionOpenClaw -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --ak version=2026.11.1 --ak reasoning_effort=high ...
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from harbor.agents.installed.openclaw import OpenClaw

from mouseion_base import MouseionAgent

_INSTALL = "npm install -g openclaw@"
_BEFORE = "--before=2026-11-26T00:00:00Z"
_RUN = "openclaw agent --local --json"
MODEL_ENTRY = {
    "id": "kit.glm-5.3-flash",
    "name": "kit.glm-5.3-flash",
    "reasoning": True,
    "maxTokens": 131072,
    "contextWindow": 524288,
}


def _strings(value: Any, fn) -> Any:
    if isinstance(value, dict):
        return {k: _strings(v, fn) for k, v in value.items()}
    if isinstance(value, list):
        return [_strings(v, fn) for v in value]
    return fn(value) if isinstance(value, str) else value


class MouseionOpenClaw(MouseionAgent, OpenClaw):
    HOME_DIRS = ("$HOME/.openclaw",)
    INSTALL_RECORD = (
        '. "$HOME/.nvm/nvm.sh" --no-use; nvm use 24 >/dev/null; node --version; openclaw --version; npm ls -g --all'
    )
    RUN_MARK = _RUN
    _DEFAULT_CONFIG: dict[str, Any] = {"models": {"providers": {"openai": {"models": [MODEL_ENTRY]}}}}

    def _build_full_openclaw_config(self) -> dict[str, Any]:
        return _strings(super()._build_full_openclaw_config(), self.trial_url)

    def edit_command(self, command: str) -> str:
        if _INSTALL in command and _BEFORE not in command:
            command = command.replace(_INSTALL, f"npm install -g {_BEFORE} openclaw@")
        return command

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None):
        if "openclaw.upload.json" in command and "cp " in command:
            src = Path(self.logs_dir) / "openclaw.upload.json"
            if src.is_file():
                await environment.upload_file(src, "/logs/agent/openclaw.upload.json")
        return await super().exec_as_agent(
            environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec
        )
