"""Mouseion's Harbor wrapper for OpenCode 2.2.7 (recording run 1, prepared 2026-11-26).

Harbor 0.27.0's own `OpenCodeV2` adapter (harbor/agents/installed/opencode_v2.py: npm @opencode/cli into
~/.harbor/agents/opencode-v2, `opencode run --standalone ... --format=json --thinking --auto`) as shipped, through
the shared mixin (mouseion_base.py), with these changes and nothing else
(research/opencode-versions/harbor.md):
1. One recording id per trial: `__TRIAL__` in the base URL (it reaches OpenCode inside opencode.json, which the
   adapter writes with a shell command, so the mixin's command rewrite covers it) becomes the trial's folder name.
2. After the run, the installed package versions go to /logs/agent/install.txt (the wrapper binary and the native
   platform package it chose), and /tmp/opencode (OpenCode's approved temp dir: truncated tool outputs) to
   /logs/agent/home.tgz. OpenCode's session database and log need nothing: the adapter already puts the XDG
   config, data and state dirs under /logs/agent/opencode-v2/.
3. POST_EXIT_WAIT waits, up to 30 s, until OpenCode's server child (`opencode serve --stdio --port 0`, spawned by
   `run --standalone`) has exited. OpenCode sends nothing after its last reply on purpose: the title request goes
   out when the prompt is admitted, alongside the first model request, and `run` exits once the session is idle,
   which ends the server's lease (EOF on its stdin, SIGTERM, a forced kill after 3 s). The wait only keeps Harbor's
   teardown from cutting that shutdown short (an in-flight title request of a very short run, the database's last
   writes). It adds no request of its own, scans /proc (task images may lack pgrep) and keeps OpenCode's exit
   status.

Unchanged on purpose: the effort goes in as Harbor does it, `--ak reasoning_effort=high` → `--model=…#high` (the
`high` variant: `reasoning_effort: "high"` in every main request); the provider id stays `openai` from
`-m openai/kit.glm-5.3-flash`, which brings OpenCode's OpenAI plugin: no output limit, `store: false`, and a title
attempted first with the catalog's small OpenAI model (NOTES.md, "For the user").

Use: PYTHONPATH=<this folder> harbor run -a mouseion_opencode:MouseionOpenCode -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=2.2.7 --ak reasoning_effort=high ...
"""
from __future__ import annotations

from harbor.agents.installed.opencode_v2 import OpenCodeV2

from mouseion_base import MouseionAgent

_PKG = "$HOME/.harbor/agents/opencode-v2/node_modules"
_SERVER = "serve --stdio --port 0"


class MouseionOpenCode(MouseionAgent, OpenCodeV2):
    HOME_DIRS = ("/tmp/opencode",)
    INSTALL_RECORD = (
        f'"{_PKG}/.bin/opencode" --version; '
        f'for p in "{_PKG}"/@opencode/*/package.json; do '
        "grep -m1 -o '\"name\": *\"[^\"]*\"' \"$p\"; grep -m1 -o '\"version\": *\"[^\"]*\"' \"$p\"; done"
    )
    RUN_MARK = " run --standalone "
    # keeps OpenCode's exit status for Harbor (the mixin appends this after `; `)
    POST_EXIT_WAIT = (
        "rc=$?; for _ in $(seq 1 60); do alive=; for p in /proc/[0-9]*; do "
        f"tr '\\0' ' ' < \"$p/cmdline\" 2>/dev/null | grep -q -- '{_SERVER}' && alive=1 && break; done; "
        '[ -z "$alive" ] && break; sleep 0.5; done; exit $rc'
    )
