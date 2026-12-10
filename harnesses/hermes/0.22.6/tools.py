"""Hermes's tools in the bare runner: stubs that refuse.

Replay doesn't call them: it answers every call with the result Hermes sent (the next recorded request carries it),
so token identity tests the harness and the wire, not tools. A live run needs real tools to do a task; rebuilding
Hermes's 19 (terminal's capture window and hints, read_file's dedup, write_file's stale-write guard, …) is not
done yet. Each stub answers in Hermes's error envelope, so a live smoke run with tools on stays well-formed.
"""
from __future__ import annotations

import json
from typing import Any

REFUSAL = "This tool is not implemented in the Mouseion rebuild of Hermes Agent 0.22.6 (tools.py is a stub)."


def call(tool: str, args: Any) -> str:
    """Hermes's `tool_error` envelope (tools/registry.py): json.dumps({"error": ...}, ensure_ascii=False)."""
    return json.dumps({"error": REFUSAL}, ensure_ascii=False)
