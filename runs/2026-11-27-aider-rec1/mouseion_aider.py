"""Mouseion's Harbor wrapper for Aider 0.86.2 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `Aider` adapter (`harbor/agents/installed/aider.py`) as shipped, with `harbor_ext/
mouseion_base.py`'s shared behaviour and these changes (research/aider-versions/harbor.md §5; the user's decisions,
docs/overnight-2026-11-26.md item 17 and plan-automation.md §4 decision 11):

1. One recording id per trial (mixin): `__TRIAL__` in the base URL becomes the trial's folder name. The adapter puts
   the URL in two places, both in the run's environment and both rewritten by the mixin's `exec_as_agent`:
   `OPENAI_BASE_URL` and the JSON in `AIDER_API_KEY_SETTINGS` (`aider/extra_params.api_base`, which the launch shell
   writes to a model-settings file; that is the URL LiteLLM uses).
2. **Aider pinned at 0.86.2.** The adapter pipes `https://aider.chat/install.sh` (Astral's uv installer pinned to uv
   0.5.9) into `sh`, which ends with `uv tool install --force --python python3.12 --with pip aider-chat@latest`. The
   wrapper downloads the same script, keeps its sha256 (`/tmp/aider-install.sha256`, into `install.txt`), refuses to
   go on if the script no longer says `aider-chat@latest`, and runs it with that one word changed to
   `aider-chat==0.86.2`. Aider pins its own dependencies exactly (litellm 1.81.10, openai 2.20.0, httpx 0.28.1, …),
   so the pin freezes LiteLLM too; only `pip` (the installer's `--with pip`) floats.
3. **Reasoning effort reaches the wire:** `--no-check-model-accepts-settings` after `--yes`. Harbor turns
   `--ak reasoning_effort=high` into `--reasoning-effort high`, which Aider otherwise drops for a model it doesn't
   know ("does not support 'reasoning_effort', ignoring"); with the flag it rides in `extra_body` and every request
   (main, commit message, summary) ends with `"reasoning_effort":"high"`.
4. **Telemetry off:** `--no-analytics` after `--yes` (else about 10% of fresh homes are asked to opt in to PostHog,
   and `--yes` says yes). No model-facing change.
5. What was installed (mixin, `INSTALL_RECORD`): the installer's sha256, uv's version, the tool list, the tool
   environment's full `uv pip freeze` (litellm, openai, httpx, tiktoken, tree-sitter, …), `aider --version`, the
   container's locale variables (they decide Aider's "Reply in <Language>." line), `uname -a`, in
   `/logs/agent/install.txt`.
6. Aider's home and task-folder state (mixin, `HOME_DIRS`): `$HOME/.aider` (analytics id, the cached price map,
   installs.json, the version-check stamp) and `/app/.aider.input.history` → `/logs/agent/home.tgz`. The chat
   history is already in `/logs/agent/aider.chat.history.md` and the output in `/logs/agent/aider.txt`.

Not changed, and why:
- **No wait after the run** (`POST_EXIT_WAIT`): Aider's last request can be a chat-history summary from its
  summarizer thread, but the interpreter joins that (non-daemon) thread before the process exits, so the command
  returns only after it.
- `--no-detect-urls`, `--no-gitignore`, `--no-auto-commits`, `--no-auto-lint`: not added; they change what the model
  sees or what Aider does (URLs in a task are scraped into the prompt after a Playwright install attempt; `.aider*`
  is added to `/app/.gitignore`; every applied edit is committed; Python files are linted). Window, map tokens and
  output limits as shipped (decision 11).
- Under `--yes` Aider runs no shell command (the `whole` edit format has none, and shell commands need an explicit
  yes): in Terminal-Bench it is a one-shot editor, as shipped (decision 17).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_aider:MouseionAider -m openai/<model>
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name <VAR> --api-format openai_chat_completions
     --ak reasoning_effort=high ...
"""
from __future__ import annotations

from harbor.agents.installed.aider import Aider
from mouseion_base import MouseionAgent

VERSION = "0.86.2"
INSTALL_FROM = "curl -LsSf https://aider.chat/install.sh | sh"
INSTALL_TO = ("curl -LsSf https://aider.chat/install.sh -o /tmp/aider-install.sh && "
              "sha256sum /tmp/aider-install.sh > /tmp/aider-install.sha256 && "
              "grep -q 'aider-chat@latest' /tmp/aider-install.sh && "
              f"sed 's/aider-chat@latest/aider-chat=={VERSION}/' /tmp/aider-install.sh | sh")
RUN_FROM = "aider --yes "
RUN_TO = "aider --yes --no-analytics --no-check-model-accepts-settings "
_ENV = 'if [ -f "$HOME/.local/bin/env" ]; then . "$HOME/.local/bin/env"; else export PATH="$HOME/.local/bin:$PATH"; fi'


class MouseionAider(MouseionAgent, Aider):
    HOME_DIRS = ('"$HOME/.aider"', "/app/.aider.input.history")
    INSTALL_RECORD = (f"{_ENV}; cat /tmp/aider-install.sha256; uv --version; "
                      "uv tool list --show-with --show-version-specifiers || uv tool list; "
                      'uv pip freeze --python "$(uv tool dir)/aider-chat/bin/python"; aider --version; '
                      'echo "LANG=${LANG:-} LC_ALL=${LC_ALL:-} LANGUAGE=${LANGUAGE:-} LC_MESSAGES=${LC_MESSAGES:-}"; '
                      "uname -a")
    RUN_MARK = RUN_FROM

    def edit_command(self, command: str) -> str:
        if INSTALL_FROM in command:
            command = command.replace(INSTALL_FROM, INSTALL_TO, 1)
        if RUN_FROM in command:
            command = command.replace(RUN_FROM, RUN_TO, 1)
        return command
