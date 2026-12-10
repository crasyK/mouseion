"""Trae Agent e839e55's tools for `live` (stubs: Mouseion's runners never execute model-chosen commands on the
homeserver). Replay never computes a tool text: it takes Trae's own from the recording (the `function_call_output`
items of the next request).

What the real tools answer (trae_agent/tools/*.py, MIT, Copyright 2025 ByteDance Ltd. and/or its affiliates;
research/trae-agent-versions/tool-results.md): a result is `str(output)` + `\\nError: <error>` when the tool reports
an error, then stripped (openai_client.py parse_tool_call_result). `task_done` never answers: the run ends first.
"""
from __future__ import annotations

from typing import Any

REFUSAL = "Tools are stubs in Mouseion's runner: nothing was executed."


def result_text(output: str | None, error: str | None) -> str:
    """openai_client.py parse_tool_call_result."""
    text = "" if output is None else str(output)
    if error:
        text += f"\nError: {error}"
    return text.strip()


def run_tool(tool: str, args: Any) -> str:
    if tool == "sequentialthinking":
        return result_text(None, "Tools are stubs in Mouseion's runner.")
    return result_text(None, REFUSAL)
