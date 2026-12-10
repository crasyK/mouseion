"""Tool stand-ins for the Mistral Vibe 3.1.5 rebuild's `live` mode (never run in Mouseion's checks).

Vibe's ten tools (todo, unified_harness_scratchpad, search_tool_functions, run_typescript with its embedded
TypeScript sandbox and `tools.*` namespace, wait, read_file, write_file, edit, bash, skill) are the environment's,
not the harness file's: harness.yaml declares them with Vibe's own descriptions and schemas, and `replay` answers
each call with the result Vibe sent (tool-results.md: the tool's structured result as compact JSON with sorted keys,
or the large-output note with a saved file, an excerpt and an inferred type). Mouseion's runners never execute
model-chosen commands, so `live` refuses every call; `--no-tools` answers with a fixed text.
"""
from __future__ import annotations

import json
from typing import Any

REFUSAL = {"result": {"type": "error", "error": {"name": "ToolUnavailable",
                                                 "message": "Mouseion's runner does not execute tools."}}}
NO_TOOLS = "Tools are disabled in this smoke test."


def run(tool: str, args: Any, no_tools: bool) -> str:
    if no_tools:
        return NO_TOOLS
    return json.dumps(REFUSAL, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
