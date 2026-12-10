#!/usr/bin/env python3
"""Headless run of DeerFlow 2.2.0 on one question, as its README's "Embedded Python Client" runs it
(`DeerFlowClient(config_path=...)`, one `stream(question)`), with Mouseion's config and a world log.

    python deerflow_run.py --question-file Q.txt --world /out/mouseion-world.jsonl [--answer FILE] [--config-out FILE]

Nothing of DeerFlow is changed. The config is DeerFlow's own `config.example.yaml` (what `make config` copies to
`config.yaml`) with two edits (`make_config` below, Mouseion's settings):

| Key | Value | Why |
|---|---|---|
| `models` | one entry: DeerFlow's own commented example "Z.AI GLM-5.3-Flash" with `model: z-ai/glm-5.3-flash` and `api_base: $OPENAI_BASE_URL` (the proxy's `.../r/<trial>/v1`); everything else as the example (`PatchedChatDeepSeek`, `max_tokens` 131072, `temperature` 1.0, `top_p` 0.95, `reasoning` thinking required, effort default high, `extra_body.tool_stream`) | the model; DeerFlow's own profile for it |
| `tools`, `web_search` | the example's commented SearXNG entry, `base_url: http://127.0.0.1:8088` (`bcp_searxng_server.py`), `max_results: 5` | BrowseComp-Plus's BM25 search as DeerFlow's self-hosted search provider |

The other tools stay as the example has them (`web_fetch` (Jina), `image_search` (DuckDuckGo), the file tools; `bash` is
not bound: `sandbox.allow_host_bash: false`). They reach no outside service here: the trial's network has no route
out, so `web_fetch` and `image_search` answer DeerFlow's own error texts. DeerFlowClient's defaults: thinking on,
subagents off, plan mode off, recursion limit 100. The key is the placeholder `OPENAI_API_KEY` (the sandbox's).

The world log gets lines of its own beside the search server's: `{kind: "start", dns_probe, ts, date_local, date_utc, tz,
question, thread_id, config_sha256, versions}` (`dns_probe`: what looking up Jina's host answers, str of the error) before the run; `{kind: "state", ts, n, ids, summary_text}` for each
`values` event whose messages or summary changed (`ids`: `[id, type, tool_call_id]` per message, DeerFlow's random
uuid4 message ids, which its artifact handles hash with the thread id); and `{kind: "end", ts, error, title, answer,
messages, events}` after it (`messages` the last state's messages as DeerFlow serialises them, `events` the count per
event type). The thread id is drawn here (`uuid4`, as DeerFlowClient draws it when given none) and passed to
`stream`.
The process exits as soon as the stream ends (DeerFlow's memory queue waits 30 s on a daemon timer and never fires in
a one-shot embedded run).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import traceback
import uuid
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml

MODEL = os.environ.get("MOUSEION_MODEL", "z-ai/glm-5.3-flash")
EXAMPLE = Path(os.environ.get("DEER_FLOW_SRC", "/opt/deer-flow")) / "config.example.yaml"
SEARCH = "http://127.0.0.1:8088"
VERSIONS = ("deerflow-harness", "langchain", "langchain-core", "langchain-openai", "langchain-deepseek",
            "langgraph", "openai", "httpx", "pydantic", "tiktoken")


def make_config(example: Path) -> dict[str, Any]:
    c = yaml.safe_load(example.read_text("utf-8"))
    c["models"] = [{
        "name": "glm-5.3-flash", "display_name": "GLM-5.3-Flash",
        "use": "deerflow.models.patched_deepseek:PatchedChatDeepSeek",
        "model": MODEL, "api_base": "$OPENAI_BASE_URL", "api_key": "$OPENAI_API_KEY",
        "timeout": 600.0, "max_retries": 2, "temperature": 1.0, "top_p": 0.95, "max_tokens": 131072,
        "context_window": 1000000, "supports_vision": True, "stream_usage": False,
        "reasoning": {"thinking": "required", "dialect": "openai_extra_body", "history": "clear",
                      "effort": {"values": ["low", "high", "max"], "default": "high",
                                 "aliases": {"minimal": "low", "medium": "high"}}},
        "extra_body": {"tool_stream": True},
    }]
    tools = []
    for t in c["tools"]:
        if t.get("name") == "web_search":
            t = {"name": "web_search", "group": "web", "use": "deerflow.community.searxng.tools:web_search_tool",
                 "base_url": SEARCH, "max_results": 5}
        tools.append(t)
    c["tools"] = tools
    return c


def dns_probe() -> str:
    """What a name lookup of Jina's host answers here (str of the gaierror), "" when it resolves: the trial has no DNS,
    so web_fetch fails with this text inside its own (DeerFlow's Jina client wraps it in httpx's ConnectError)."""
    import socket
    try:
        socket.getaddrinfo("r.jina.ai", 443)
    except OSError as e:
        return str(e)
    return ""


def log(path: str, entry: dict[str, Any]) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def versions() -> dict[str, str]:
    out = {}
    for p in VERSIONS:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = ""
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--question-file", required=True)
    ap.add_argument("--world", required=True)
    ap.add_argument("--answer")
    ap.add_argument("--config-out", default=str(Path.home() / "config.yaml"))
    a = ap.parse_args()
    question = Path(a.question_file).read_text("utf-8").strip()
    text = yaml.safe_dump(make_config(EXAMPLE), sort_keys=False, allow_unicode=True)
    Path(a.config_out).write_text(text, "utf-8")
    now = datetime.now().astimezone()
    thread_id = str(uuid.uuid4())
    log(a.world, {"kind": "start", "dns_probe": dns_probe(), "ts": time.time(), "date_local": now.isoformat(),
                  "date_utc": datetime.now(timezone.utc).isoformat(), "tz": str(now.tzinfo),
                  "question": question, "thread_id": thread_id, "config_sha256": hashlib.sha256(text.encode()).hexdigest(),
                  "example_sha256": hashlib.sha256(EXAMPLE.read_bytes()).hexdigest(), "versions": versions()})

    from deerflow.client import DeerFlowClient  # DeerFlow's own

    events: Counter[str] = Counter()
    last: dict[str, Any] = {}
    error = None
    try:
        client = DeerFlowClient(config_path=a.config_out)
        seen: tuple = ()
        for ev in client.stream(question, thread_id=thread_id):
            events[ev.type] += 1
            if ev.type == "values":
                last = ev.data
                ids = [[m.get("id"), m.get("type"), m.get("tool_call_id")] for m in ev.data.get("messages") or []]
                key = (json.dumps(ids), ev.data.get("summary_text"))
                if key != seen:
                    seen = key
                    log(a.world, {"kind": "state", "ts": time.time(), "n": events["values"], "ids": ids,
                                  "summary_text": ev.data.get("summary_text")})
    except BaseException as e:  # noqa: BLE001
        error = f"{type(e).__name__}: {e}"
        traceback.print_exc()
    msgs = last.get("messages") or []
    answer = ""
    for m in reversed(msgs):
        if m.get("type") == "ai" and isinstance(m.get("content"), str) and m["content"] and not m.get("tool_calls"):
            answer = m["content"]
            break
    log(a.world, {"kind": "end", "ts": time.time(), "error": error, "title": last.get("title"), "answer": answer,
                  "messages": msgs, "events": dict(events)})
    if a.answer:
        Path(a.answer).write_text(answer, "utf-8")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(1 if error else 0)


if __name__ == "__main__":
    sys.exit(main())
