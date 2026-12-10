"""ChatDev's workflow file as its loader reads it (check/check.py load_config → utils/io_utils.read_yaml, PyYAML's
FullLoader; utils/vars_resolver.py: `${NAME}` from the file's `vars`, then the environment), for the rebuild's graph
and the static check. Ported from OpenBMB/ChatDev v2.2.0 (Apache License 2.0).
"""
from __future__ import annotations

import os
import re
from typing import Any

import yaml

_P = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
_ONLY = re.compile(r"^\s*\$\{([A-Za-z0-9_]+)\}\s*$")


def load(path: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        data = yaml.load(f, Loader=yaml.FullLoader)
    env = dict(os.environ if env is None else env)
    raw = dict(data.get("vars") or {})
    done: dict[str, Any] = {}

    def lookup(name: str, stack: tuple[str, ...]) -> Any:
        if name in done:
            return done[name]
        if name in stack:
            raise ValueError(f"placeholder cycle at {name}")
        if name in raw:
            done[name] = value(raw[name], stack + (name,))
            return done[name]
        if name in env:
            return env[name]
        return "${" + name + "}"   # left as written: the rebuild never uses BASE_URL or API_KEY from the file

    def value(v: Any, stack: tuple[str, ...] = ()) -> Any:
        if isinstance(v, str):
            m = _ONLY.fullmatch(v)
            if m:
                return lookup(m.group(1), stack)
            return _P.sub(lambda m: str(lookup(m.group(1), stack)), v)
        if isinstance(v, list):
            return [value(x, stack) for x in v]
        if isinstance(v, dict):
            return {k: value(x, stack) for k, x in v.items()}
        return v

    return value(data)


def system_prompt(design: dict[str, Any], node_id: str) -> str:
    """AgentNodeExecutor._build_system_prompt without skills: the node's role."""
    node = next(n for n in design["graph"]["nodes"] if n["id"] == node_id)
    return node["config"].get("role") or ""
