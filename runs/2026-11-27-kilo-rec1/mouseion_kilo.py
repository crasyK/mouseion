"""Mouseion's Harbor wrapper for Kilo CLI 7.8.32 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0 has no Kilo adapter. Kilo descends from OpenCode 1.x (it tracks v1.18.26) with the same CLI shape, the
same `--format=json` event stream and the same config format, so the wrapper subclasses Harbor's legacy `OpenCode`
adapter (harbor/agents/installed/opencode.py: Node via nvm or the image's packages, `npm i -g opencode-ai@<version>`,
the provider config written to ~/.config/opencode/opencode.json, `opencode --model=<p/m> run --format=json
[--variant <effort>] --thinking --dangerously-skip-permissions -- <task> 2>&1 </dev/null | stdbuf -oL tee
/logs/agent/opencode.txt` with OPENCODE_FAKE_VCS=git and XDG_DATA_HOME/XDG_STATE_HOME under /logs/agent/opencode/),
through the shared mixin (mouseion_base.py), with these changes and nothing else (research/kilo-versions/harbor.md;
the user's decisions 11 and 22, docs/overnight-2026-11-26.md item 22):
1. **Kilo's package, pinned:** `npm i -g @kilocode/cli@7.8.32` (`--ak version=7.8.32`, required) in place of
   `opencode-ai`, `kilo --version` in place of `opencode --version`. Kilo's postinstall links the platform binary into
   `$(npm root -g)/@kilocode/cli/bin/kilo`; the install then checks that binary's sha256 (474675d0…3046, from
   `@kilocode/cli-linux-x64@7.8.32`, the binary the static check ran) and fails otherwise (a musl image or a CPU
   without AVX2 gets another build).
2. **Kilo's config file:** `~/.config/kilo/kilo.json` in place of `~/.config/opencode/opencode.json` (Kilo reads
   `kilo.json[c]` first). The content is Harbor's own (`build_opencode_provider_config`): provider id `kit` from
   `-m kit/kit.glm-5.3-flash` (decision 22), its base URL (`--base-url`, `__TRIAL__` filled by the mixin), the key as
   `{env:MOUSEION_PROXY_KEY}` (`--api-key-name`) and `npm: @ai-sdk/openai-compatible` (`--api-format
   openai_chat_completions`), plus this wrapper's overlay `provider.kit.models.kit.glm-5.3-flash.reasoning: true`.
3. **Effort:** Harbor's own option, `--ak reasoning_effort=high` → `--variant high`. Kilo defines the variant only for
   a model marked `reasoning: true` (change 2); then every main request carries `"reasoning_effort":"high"` and the
   title `"none"`. Without the mark Kilo silently ignores `--variant` (research scenario ks1).
4. **Command:** `kilo` in place of `opencode`, and `--auto` (Kilo's documented headless switch: approve whatever isn't
   denied) in place of `--dangerously-skip-permissions` (hidden in Kilo, another code path). The rest is Harbor's.
5. **Environment:** `KILO_FAKE_VCS=git` in place of `OPENCODE_FAKE_VCS=git` (as Harbor does for the family: the prompt
   says `Is directory a git repo: yes`, the worktree stays `/` outside a repository), XDG dirs under
   /logs/agent/kilo/ in place of /logs/agent/opencode/, and **telemetry off** (decision 22): `KILO_TELEMETRY_LEVEL=off`
   (no PostHog `CLI Start`). The catalogs (models.dev, ai-gateway.kilo.ai's model list) stay as shipped.
   **Telemetry changes the title** (found by the static check, not known at decision 22): with it off `kilo run`
   exits about 0.1 s after the last reply, before its deferred title request is sent; with it on, the PostHog flush
   keeps the process about 1.5 s and the title is sent and then cut off. The main requests are byte-identical either
   way. NOTES.md "For the user" item 1.
6. After the run: `kilo --version`, `npm ls -g @kilocode/cli`, the binary's sha256 → /logs/agent/install.txt;
   ~/.config/kilo (kilo.json holds `{env:…}`, never the key) and ~/.cache/kilo → /logs/agent/home.tgz. Kilo's
   session database and logs are already under /logs/agent/kilo/ (XDG_DATA_HOME, XDG_STATE_HOME).

Unchanged on purpose: Harbor's ATIF conversion and error check on the event stream (same event types; the output file
stays /logs/agent/opencode.txt, which the adapter parses), skills and MCP registration (none used), `--thinking`
(output only), no `--continue`. No POST_EXIT_WAIT: the only request after the last reply is the title, which
`kilo run` itself abandons when it exits, and no child process outlives it.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_kilo:MouseionKilo -m kit/kit.glm-5.3-flash
     --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --api-format openai_chat_completions --ak version=7.8.32 --ak reasoning_effort=high ...
"""
from __future__ import annotations

import copy
from typing import Any

from harbor.agents.installed.opencode import OpenCode

from mouseion_base import MouseionAgent

VERSION = "7.8.32"
MODEL = "kit.glm-5.3-flash"
BINARY_SHA256 = "474675d07e520067440df780a239f05bded6da2ae9b78bb2b5d2c2291ab03046"
OVERLAY = {"provider": {"kit": {"models": {MODEL: {"reasoning": True}}}}}
# the pinned binary is the platform package's (2026-11-30: on the PC, `@kilocode/cli/bin/kilo` was npm's launcher,
# sha256 9a87f9e3…, not the binary; the platform package sits beside or inside @kilocode/cli)
_BINARY = ('r="$(npm root -g)"; bin=""; for c in "$r/@kilocode/cli-linux-x64/bin/kilo" '
           '"$r/@kilocode/cli/node_modules/@kilocode/cli-linux-x64/bin/kilo" "$r/@kilocode/cli/bin/kilo"; '
           'do [ -f "$c" ] && [ "$(sha256sum "$c" | cut -d" " -f1)" = "' + BINARY_SHA256 + '" ] && { bin="$c"; break; }; done; '
           '[ -n "$bin" ] || bin="$r/@kilocode/cli/bin/kilo"')
_CHECK_BINARY = (
    f'{_BINARY}; sum=$(sha256sum "$bin" | cut -d" " -f1); echo "kilo binary $bin sha256 $sum"; '
    f'[ "$sum" = "{BINARY_SHA256}" ] || {{ echo "Kilo binary sha256 $sum, want {BINARY_SHA256}" >&2; exit 1; }}'
)
_NVM = "[ -f ~/.nvm/nvm.sh ] && . ~/.nvm/nvm.sh; "


class MouseionKilo(MouseionAgent, OpenCode):
    HOME_DIRS = ("$HOME/.config/kilo", "$HOME/.cache/kilo")
    INSTALL_RECORD = f"{_NVM}kilo --version; npm ls -g @kilocode/cli; {_BINARY}; sha256sum \"$bin\""
    RUN_MARK = " run --format=json "

    def __init__(self, *args: Any, opencode_config: dict[str, Any] | None = None, **kwargs: Any) -> None:
        config = self._deep_merge(copy.deepcopy(OVERLAY), copy.deepcopy(opencode_config or {}))
        super().__init__(*args, opencode_config=config, **kwargs)
        if getattr(self, "_version", None) != VERSION:
            raise ValueError(f"MouseionKilo records Kilo {VERSION} only: pass --ak version={VERSION}")

    def get_version_command(self) -> str | None:
        return f"{_NVM}kilo --version"

    def edit_command(self, command: str) -> str:
        # install (change 1): Kilo's package, then the binary's sha256
        if "npm i -g opencode-ai@" in command:
            command = command.replace("npm i -g opencode-ai@", "npm i -g @kilocode/cli@")
            command = command.replace("&& opencode --version", f"&& kilo --version && {_CHECK_BINARY}")
        # config (change 2)
        command = command.replace("mkdir -p ~/.config/opencode && echo ", "mkdir -p ~/.config/kilo && echo ")
        command = command.replace(" > ~/.config/opencode/opencode.json", " > ~/.config/kilo/kilo.json")
        command = command.replace("mkdir -p ~/.config/opencode/skills", "mkdir -p ~/.config/kilo/skills")
        command = command.replace("~/.config/opencode/skills/", "~/.config/kilo/skills/")
        # run (change 4): only in the part before the task, which follows the first " -- "
        if self.RUN_MARK in command and " -- " in command:
            head, tail = command.split(" -- ", 1)
            head = head.replace("; opencode --model=", "; kilo --model=").replace(" --dangerously-skip-permissions", " --auto")
            command = f"{head} -- {tail}"
        return command

    async def exec_as_agent(self, environment, command: str, env: dict[str, str] | None = None,
                            cwd: str | None = None, timeout_sec: int | None = None) -> Any:
        if env is not None:  # change 5
            env = dict(env)
            if env.pop("OPENCODE_FAKE_VCS", None) is not None:
                env["KILO_FAKE_VCS"] = "git"
            for k in ("XDG_DATA_HOME", "XDG_STATE_HOME"):
                if k in env:
                    env[k] = env[k].replace("/opencode/", "/kilo/")
            env["KILO_TELEMETRY_LEVEL"] = "off"
        return await super().exec_as_agent(environment, command, env=env, cwd=cwd, timeout_sec=timeout_sec)
