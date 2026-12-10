"""Mouseion's Harbor wrapper for fx 0.0.16 (recording run 1, prepared 2026-11-26 night).

Harbor 0.27.0's own `Fx` adapter (harbor/agents/installed/fx.py, agent name `fx`: the board's, which ran fx 0.0.16
from the stable channel; `fx_dev.py` would upgrade to the dev channel), through the shared mixin (mouseion_base.py):
install with `curl -fsSL https://fx.sh/setup.sh | bash -s -- v0.0.16`; `~/.fx/settings.json` = {"providers":
{"runtime": {"protocol": "openai-chat-completions", "base_url": <url>, "auth": {"type": "bearer", "env":
"AI_GATEWAY_API_KEY"}}}}; then `fx ask --yolo --json -- <task> < /dev/null | stdbuf -oL tee /logs/agent/fx.json` with
AI_GATEWAY_API_KEY=<key>, FX_AUTO_UPGRADE=0, FX_MODEL=kit.glm-5.3-flash, FX_PROVIDER=runtime, FX_SOUND=0; afterwards
Harbor copies the run's session folders to /logs/agent/sessions/v2/. These changes and nothing else
(research/fx-versions/harbor.md §5; harnesses/fx/0.0.16/NOTES.md):

1. **A forwarder inside the trial container** (the user's decisions 6 and 11, 2026-11-26). fx 0.0.16 refuses a plain
   `http` base URL unless its host is loopback (configured_provider.zig validate_url: InsecureBaseUrl), and the
   recording proxy is `http://192.0.2.1:8788`. So the settings' base_url becomes
   `http://127.0.0.1:8788/r/<trial>/v1`, and the run command starts `mouseion-fwd` (mouseion-fwd.c here, a static
   x86-64 binary uploaded to /opt/mouseion/, sha256 checked before and after the upload) on 127.0.0.1:8788 relaying
   raw TCP to the proxy's host and port taken from `--base-url`. The relay doesn't parse HTTP: the proxy receives the
   bytes fx wrote. Against a direct connection (impossible here) exactly one header value differs, and fx writes it
   itself: `host: 127.0.0.1:8788` instead of `host: 192.0.2.1:8788` (fx names the host of its base URL); the
   request line, every other header, the body and the answer are unchanged, and the proxy sees the container as the
   TCP peer as before (the relay runs inside it). The relay is stopped when fx exits; fx's exit status is kept. Its log
   (/logs/agent/mouseion-fwd.log) holds one line per connection with byte counts only.
2. One recording id per trial: the settings file is written by the adapter in Python (`_build_settings`), so the base
   URL goes through `trial_url` there; `__TRIAL__` becomes the trial's folder name.
3. **The binary pinned:** after Harbor's install (setup.sh downloads https://releases.fx.sh/v0.0.16/
   fx-linux-x86_64.tar.gz without a checksum), `~/.local/bin/fx` must have sha256
   b8670dcc121b4289e2bdcd2a3e226fd64e3def53c976c42b42de72ee69f66cae (the release tarball's, sha256 f0fb822c…0599),
   else the trial's setup fails (the user's decision 11: everything pinned; wrappers check what they download).
4. After the run: `fx --version`, `fx status --json` (build_revision), the sha256 of fx and of the forwarder, `uname
   -r` go to /logs/agent/install.txt; `$HOME/.fx` (settings, sessions, history; no key: the key is only in the
   environment) is saved as /logs/agent/home.tgz.

Unchanged on purpose: Harbor's command, flags and environment; **no effort** (the user's decision 11: fx's Chat
Completions writer has no effort field, so `--ak reasoning_effort` is not passed and the proxy adds none); no window
or output limit (no `model_metadata`: fx never auto-compacts and sends no max_tokens, as shipped); no MCP servers, no
skills. fx sends nothing after its last reply, so there is no POST_EXIT_WAIT.

Use: PYTHONPATH=<this folder> harbor run -a mouseion_fx:MouseionFx -m openai/kit.glm-5.3-flash
     --base-url http://192.0.2.1:8788/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY
     --api-format openai_chat_completions --ak version=0.0.16 ...
"""
from __future__ import annotations

import hashlib
import ipaddress
import shlex
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from harbor.agents.installed.fx import Fx

from mouseion_base import MouseionAgent

FX_SHA256 = "b8670dcc121b4289e2bdcd2a3e226fd64e3def53c976c42b42de72ee69f66cae"
FWD_SHA256 = "3e12a3388bf66fe2dfa2c2c9b03b732cc78d748aa47aee80b5247d6c4541fe3c"
FWD_LOCAL = Path(__file__).resolve().parent / "mouseion-fwd"
FWD_REMOTE = "/opt/mouseion/mouseion-fwd"
FWD_PIDFILE = "/tmp/mouseion-fwd.pid"
FWD_LOG = "/logs/agent/mouseion-fwd.log"
LOCAL_LISTEN = "127.0.0.1:8788"
_RUN = "fx ask "
_PATH = 'export PATH="$HOME/.local/bin:$PATH"'


class MouseionFx(MouseionAgent, Fx):
    HOME_DIRS = ('"$HOME/.fx"',)
    INSTALL_RECORD = (
        f"{_PATH}; fx --version; FX_AUTO_UPGRADE=0 fx status --json; "
        f'sha256sum "$HOME/.local/bin/fx" {FWD_REMOTE}; uname -r'
    )
    RUN_MARK = _RUN
    _fwd_target: str = ""

    def _build_settings(self) -> dict[str, Any]:
        """Harbor's settings, with the provider's base URL on the forwarder (change 1) and the trial's id (change 2)."""
        settings = super()._build_settings()
        provider = settings["providers"]["runtime"]
        url = urlsplit(self.trial_url(provider["base_url"]))
        host = url.hostname or ""
        if url.scheme != "http" or host in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(f"expected the recording proxy's plain-http URL, got {provider['base_url']}")
        ipaddress.IPv4Address(host)  # the forwarder takes an IPv4 literal (no name resolution in the container)
        self._fwd_target = f"{host}:{url.port or 80}"
        provider["base_url"] = urlunsplit(("http", LOCAL_LISTEN, url.path, "", ""))
        return settings

    async def install(self, environment) -> None:
        await super().install(environment)
        check = (f'{_PATH}; sum=$(sha256sum "$HOME/.local/bin/fx" | cut -d" " -f1); echo "fx sha256 $sum"; '
                 f'[ "$sum" = "{FX_SHA256}" ] || {{ echo "fx sha256 $sum, want {FX_SHA256}" >&2; exit 1; }}')
        await super().exec_as_agent(environment, command=check)
        got = hashlib.sha256(FWD_LOCAL.read_bytes()).hexdigest()
        if got != FWD_SHA256:
            raise RuntimeError(f"{FWD_LOCAL} sha256 {got}, want {FWD_SHA256}")
        await environment.upload_file(FWD_LOCAL, "/tmp/mouseion-fwd")
        await self.exec_as_root(
            environment,
            command=(f"mkdir -p /opt/mouseion && mv /tmp/mouseion-fwd {FWD_REMOTE} && chmod 755 {FWD_REMOTE} && "
                     f'sum=$(sha256sum {FWD_REMOTE} | cut -d" " -f1) && [ "$sum" = "{FWD_SHA256}" ] || '
                     f'{{ echo "mouseion-fwd sha256 mismatch" >&2; exit 1; }}'),
        )

    def edit_command(self, command: str) -> str:
        if _RUN not in command:
            return command
        if not self._fwd_target:
            raise RuntimeError("the forwarder's target is unknown (configure() did not run)")
        start = (f"{FWD_REMOTE} --pidfile {FWD_PIDFILE} --log {FWD_LOG} {LOCAL_LISTEN} "
                 f"{shlex.quote(self._fwd_target)} || {{ echo 'mouseion-fwd did not start' >&2; exit 1; }}")
        stop = f'kill "$(cat {FWD_PIDFILE})" 2>/dev/null'
        return f"{start}; {{ {command}; }}; rc=$?; {stop}; exit $rc"
