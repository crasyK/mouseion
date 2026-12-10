#!/usr/bin/env python3
"""Headless run of Open Deep Research (langchain-ai/open_deep_research 1b7d2e80db9f) on one question, as its own
evaluation script runs it (`tests/run_evaluate.py`: `deep_researcher_builder.compile(checkpointer=MemorySaver())`,
`ainvoke({"messages": [{"role": "user", "content": <question>}]}, {"configurable": {...}})`), with Mouseion's
settings (`CONFIGURABLE` below) and a world log.

    python odr_run.py --question-file Q.txt --world /out/mouseion-world.jsonl [--set key=value ...] [--report FILE]

The model endpoint comes from the environment, as the OpenAI SDK reads it: `OPENAI_BASE_URL` (the proxy's
`.../r/<trial>/v1`) and `OPENAI_API_KEY`. Nothing of ODR is changed. The world log gets two lines of its own beside
the MCP server's (`bcp_mcp_server.py` writes into the same file): `{kind: "start", ts, date, question, configurable,
versions}` before the graph starts (`date` is ODR's `get_today_str()` then, the host value of every prompt) and
`{kind: "end", ts, date, error, final_report}` after it ends (`error` the exception's class and text when the graph
raised).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from importlib import metadata
from typing import Any

MODEL = "openai:" + os.environ.get("MOUSEION_MODEL", "z-ai/glm-5.3-flash")
# ODR's configurable fields for the run. Defaults kept except: the four model roles (the brief), the search
# (BrowseComp-Plus's MCP server instead of Tavily), clarification off (as ODR's own evaluation script sets it: a
# headless run has nobody to answer), and smaller research budgets so a run stays under ~30 minutes.
CONFIGURABLE: dict[str, Any] = {
    "allow_clarification": False,
    "search_api": "none",
    "mcp_config": {"url": "http://127.0.0.1:8000", "tools": ["search"], "auth_required": False},
    "max_concurrent_research_units": 3,   # default 5
    "max_researcher_iterations": 3,       # default 6
    "max_react_tool_calls": 5,            # default 10
    "summarization_model": MODEL,
    "research_model": MODEL,
    "compression_model": MODEL,
    "final_report_model": MODEL,
}
# The rerun of the six questions that hit the 10,000-token limit with reasoning alone (2026-12-10, the user):
# ODR's own output limits raised (ODR has no reasoning-effort setting). Unset: ODR's defaults, as in rec1.
for _k in ("research_model_max_tokens", "final_report_model_max_tokens"):
    if os.environ.get("ODR_" + _k.upper()):
        CONFIGURABLE[_k] = int(os.environ["ODR_" + _k.upper()])
VERSIONS = ("open_deep_research", "langgraph", "langchain", "langchain-core", "langchain-openai", "openai", "httpx",
            "langchain-mcp-adapters", "mcp", "pydantic")


def log(path: str, entry: dict[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def versions() -> dict[str, str]:
    out = {}
    for name in VERSIONS:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "(not installed)"
    return out


async def run(question: str, configurable: dict[str, Any], world: str) -> dict[str, Any]:
    from langgraph.checkpoint.memory import MemorySaver
    from open_deep_research.deep_researcher import deep_researcher_builder
    from open_deep_research.utils import get_today_str

    graph = deep_researcher_builder.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4()), **configurable}}
    log(world, {"kind": "start", "ts": time.time(), "date": get_today_str(), "question": question,
                "configurable": configurable, "versions": versions(),
                "env": {k: os.environ.get(k) for k in ("OPENAI_BASE_URL", "OPENAI_API_BASE") if k in os.environ}})
    state: dict[str, Any] = {}
    error = None
    try:
        state = await graph.ainvoke({"messages": [{"role": "user", "content": question}]}, config)
    except BaseException as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"
    log(world, {"kind": "end", "ts": time.time(), "date": get_today_str(), "error": error,
                "final_report": state.get("final_report") if isinstance(state, dict) else None})
    return state


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--question-file", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--set", action="append", default=[], help="key=JSON value, over CONFIGURABLE")
    p.add_argument("--report")
    a = p.parse_args()
    question = open(a.question_file, encoding="utf-8").read().strip()
    cfg = dict(CONFIGURABLE)
    for kv in a.set:
        k, v = kv.split("=", 1)
        cfg[k] = json.loads(v)
    state = asyncio.run(run(question, cfg, a.world))
    if a.report and isinstance(state, dict) and state.get("final_report"):
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(str(state["final_report"]))
    return 0 if isinstance(state, dict) and state.get("final_report") else 1


if __name__ == "__main__":
    sys.exit(main())
