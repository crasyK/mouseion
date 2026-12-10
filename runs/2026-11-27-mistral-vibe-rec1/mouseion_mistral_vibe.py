"""Mouseion's Harbor wrapper for Mistral Vibe 3.1.5 (recording run 1, prepared 2026-11-30).

Harbor 0.27.0's own `Vibe` adapter (harbor/agents/installed/vibe.py: uv, then `UV_OFFLINE=0 uv tool install --python
3.12 mistral-vibe==<version>`; `$VIBE_HOME/config.toml` with a `generic` OpenAI-style provider, the model's
`temperature = 0.2` and `thinking = "high"`; then `vibe --auto-approve --trust --output text --prompt=<task>
2>&1 </dev/null | tee /logs/agent/vibe.txt` with VIBE_HOME=/logs/agent/vibe-home and the key's variable) as shipped,
through the shared mixin (mouseion_base.py), with these changes and nothing else
(research/mistral-vibe-versions/harbor.md §4):
1. One recording id per trial: `__TRIAL__` in the base URL (it reaches Vibe as `api_base` in the config.toml that
   the adapter writes with a shell command, which the mixin rewrites) becomes the trial's folder name.
2. After the run, `vibe --version`, the tool's Python version and `uv pip freeze` of its environment go to
   /logs/agent/install.txt. Vibe's home needs nothing: the adapter already puts VIBE_HOME (config.toml, the session
   journal under logs/session/unified/<id>/, saved large tool outputs) under /logs/agent/.

Unchanged on purpose: the version through `--ak version=3.1.5`, the effort through `--ak reasoning_effort=high`
(→ `thinking = "high"` → `"reasoning_effort": "high"`), Harbor's temperature 0.2 (the user's decision; Vibe's own
default would be 1.0); dependencies need no freezing (the wheel pins all 100 exactly); telemetry, update checks,
auto-update and notifications off as Harbor sets them; the window as shipped (unknown for the model: Vibe assumes
262,144 tokens and compacts at 202,144). No POST_EXIT_WAIT: in programmatic mode Vibe sends nothing after its last
reply (no title, no summary), and `vibe` exits only after its app server has. Harbor writes no trajectory.json for
Vibe 3.x (its converter reads Vibe 2.x sessions; the user's decision: not needed).

Use: PYTHONPATH=<this folder> harbor run -a mouseion_mistral_vibe:MouseionVibe -m openai/kit.glm-5.3-flash
     --base-url http://<proxy>/r/__TRIAL__/v1 --api-key-name MOUSEION_PROXY_KEY --api-format openai_chat_completions
     --ak version=3.1.5 --ak reasoning_effort=high ...
"""
from __future__ import annotations

from harbor.agents.installed.vibe import Vibe

from mouseion_base import MouseionAgent


class MouseionVibe(MouseionAgent, Vibe):
    HOME_DIRS = ()
    INSTALL_RECORD = (
        'export PATH="$HOME/.local/bin:$PATH"; vibe --version; uv --version; '
        'd="$(uv tool dir)/mistral-vibe"; "$d/bin/python" --version; uv pip freeze --python "$d/bin/python"'
    )
