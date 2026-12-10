#!/usr/bin/env python3
"""Headless run of GPT-Researcher 3.8.0 (PyPI gpt-researcher 0.17.0) on one question, as its README's "PIP
package" usage runs it (`GPTResearcher(query=..., report_type="research_report")`, `await conduct_research()`,
`await write_report()`), with Mouseion's settings (the environment below) and a world log.

    python gptr_run.py --question-file Q.txt --world /out/mouseion-world.jsonl [--report FILE]

Nothing of GPT-Researcher is changed. Its configuration is its own default (`config/variables/default.py`) with these
environment variables, which its `Config` reads over the defaults (set here unless already set):

| Variable | Value | Why |
|---|---|---|
| `RETRIEVER` | `custom` | GPT-Researcher's own custom retriever, pointed at BrowseComp-Plus's search (`bcp_retriever_server.py`) |
| `RETRIEVER_ENDPOINT` | `http://127.0.0.1:8000/search` | the world server in the same container |
| `FAST_LLM`, `SMART_LLM`, `STRATEGIC_LLM` | `openai:<MOUSEION_MODEL>` | the one model (`z-ai/glm-5.3-flash`) for every role |

The model endpoint comes from the environment as GPT-Researcher reads it: `OPENAI_BASE_URL` (the proxy's
`.../r/<trial>/v1`, passed to `ChatOpenAI` as `openai_api_base`) and `OPENAI_API_KEY`. `CONTEXT_FILTER` stays `auto`,
which without `TYPESAFE_API_KEY` is GPT-Researcher's local keyword (BM25) filter: no embedding model is built or
called (`EMBEDDING` keeps its default and is never used). Reasoning effort is not sent: GPT-Researcher sends
`reasoning_effort` only for the OpenAI models it lists (`SUPPORT_REASONING_EFFORT_MODELS`).

The world log gets two lines of its own beside the retriever's: `{kind: "start", ts, date_utc, date_local, question,
settings, versions}` before the research (`date_utc` is the sub-query prompt's date, `datetime.now(timezone.utc)
.strftime('%B %d, %Y')`; `date_local` the report prompt's `date.today()`), and `{kind: "end", ts, date_utc,
date_local, error, agent, role, context, report}` after it (`error` the exception's class and text when one was
raised; `context` the research context GPT-Researcher hands its report prompt).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import date, datetime, timezone
from importlib import metadata
from typing import Any

MODEL = os.environ.get("MOUSEION_MODEL", "z-ai/glm-5.3-flash")
SETTINGS = {
    "RETRIEVER": "custom",
    "RETRIEVER_ENDPOINT": "http://127.0.0.1:8000/search",
    "FAST_LLM": "openai:" + MODEL,
    "SMART_LLM": "openai:" + MODEL,
    "STRATEGIC_LLM": "openai:" + MODEL,
}
REPORT_TYPE = "research_report"
VERSIONS = ("gpt-researcher", "langchain", "langchain-core", "langchain-openai", "langchain-text-splitters", "openai",
            "httpx", "requests", "json-repair", "tiktoken", "pydantic")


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


def dates() -> dict[str, str]:
    return {"date_utc": datetime.now(timezone.utc).strftime("%B %d, %Y"), "date_local": str(date.today())}


async def run(question: str, world: str) -> tuple[str | None, str | None]:
    for k, v in SETTINGS.items():
        os.environ.setdefault(k, v)
    from gpt_researcher import GPTResearcher

    settings = {k: os.environ.get(k) for k in (*SETTINGS, "CONTEXT_FILTER", "TYPESAFE_API_KEY", "LLM_KWARGS",
                                               "OPENAI_BASE_URL", "CONFIG_PATH")}
    settings["TYPESAFE_API_KEY"] = "(set)" if settings["TYPESAFE_API_KEY"] else None
    log(world, {"kind": "start", "ts": time.time(), **dates(), "question": question, "report_type": REPORT_TYPE,
                "settings": settings, "versions": versions()})
    researcher = None
    report = error = None
    try:
        researcher = GPTResearcher(query=question, report_type=REPORT_TYPE)
        await researcher.conduct_research()
        report = await researcher.write_report()
    except BaseException as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"
    ctx = getattr(researcher, "context", None)
    log(world, {"kind": "end", "ts": time.time(), **dates(), "error": error,
                "agent": getattr(researcher, "agent", None), "role": getattr(researcher, "role", None),
                "context": ctx if isinstance(ctx, str) else json.loads(json.dumps(ctx, default=str)),
                "report": report})
    return report, error


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--question-file", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--report")
    a = p.parse_args()
    question = open(a.question_file, encoding="utf-8").read().strip()
    report, error = asyncio.run(run(question, a.world))
    if a.report and report:
        with open(a.report, "w", encoding="utf-8") as f:
            f.write(report)
    return 0 if report and not error else 1


if __name__ == "__main__":
    sys.exit(main())
