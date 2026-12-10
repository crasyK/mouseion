"""Vanna 2.0.2's wire: OpenAILlmService (integrations/openai/llm.py) through the OpenAI SDK 2.16.0 and httpx 0.28.1
(the release-date lock, runs/2026-12-10-vanna-rec1/requirements-lock-py312.txt), streaming as AgentConfig's default
asks (research/vanna-versions/request-assembly.md).

The body: `chat.completions.create(model=…, messages=…, tools=…, tool_choice="auto", stream=True)`, which the SDK
writes in its own parameter order (messages, model, stream, tool_choice, tools) and httpx serialises with
`json.dumps(ensure_ascii=False, separators=(",", ":"))`. No temperature (AgentConfig's 0.7 never reaches the
payload), no max_tokens (None), no reasoning effort, no stream_options. Messages as _build_payload writes Vanna's
LlmMessages: system `{role, content}` first, the user's question, each reply with calls as `{role, content, tool_calls}`
(content "" when the reply had no text; each call `{id, type, function: {name, arguments: json.dumps(args)}}`), each
result `{role, content, tool_call_id}`. Reasoning never goes back: the stream reader keeps only `content` and
`tool_calls` deltas (`reasoning`, `reasoning_details` and `reasoning_content` are dropped).

Ported from Vanna 2.0.2 (MIT License, Copyright (c) 2024 Vanna.AI).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fausth.render import args_text
from fausth.values import parse_json

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import sse  # noqa: E402
from mouseion_lib.chat import dumps  # noqa: E402,F401  (httpx 0.28.1's compact, non-ASCII-keeping JSON)

import tools as vtools  # noqa: E402


def body(request: dict[str, Any], model: str) -> dict[str, Any]:
    messages: list[dict[str, Any]] = []
    if request["system"]:
        messages.append({"role": "system", "content": request["system"]})
    for m in request["messages"]:
        if m["role"] == "user":
            messages.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("text") or ""}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": c["call_id"], "type": "function",
                                      "function": {"name": c["tool"], "arguments": args_text(c)}}
                                     for c in m["tool_calls"]]
            messages.append(msg)
        elif m["role"] == "tool":
            messages.append({"role": "tool", "content": m["text"], "tool_call_id": m["call_id"]})
        else:
            raise ValueError(f"Vanna sends no {m['role']!r} message")
    b: dict[str, Any] = {"messages": messages, "model": model, "stream": True}
    if request.get("tools"):
        b["tool_choice"] = "auto"
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"]}} for t in request["tools"]]
    return b


# ---------------------------------------------------------------- the answer

def retried(status: int | None) -> bool:
    """The SDK's _should_retry (max_retries 2): no answer at all (a connection error or a timeout before the
    headers), 408, 409, 429, >= 500. A stream that breaks after its headers is not sent again."""
    return not status or status in (408, 409, 429) or status >= 500


class StreamError(Exception):
    """What makes the SDK's stream, and so Agent.send_message, raise: a chunk with `error`, data that isn't JSON."""


@dataclass
class Reply:
    content: str | None
    calls: list[dict[str, Any]] = field(default_factory=list)   # {id, name, arguments} as Vanna keeps them
    reasoning: str = ""                                          # for the log only; never sent back
    finish: str | None = None


def parse_stream(text: str) -> Reply:
    """OpenAILlmService.stream_request over the SDK's chunks, then Agent._handle_streaming_response: the text deltas
    joined (an empty piece skipped), the calls by `index` (or 0) in the order their index first came: an id or a name
    overwrites the last one, argument pieces are joined; a call that never got a name is dropped. [DONE] ends the
    stream; a chunk without choices is skipped."""
    content = ""
    builders: dict[int, dict[str, Any]] = {}
    reasoning = ""
    finish = None
    for ev in sse.events(text):
        if ev.data.startswith("[DONE]"):
            break
        try:
            data = json.loads(ev.data)
        except ValueError as e:
            raise StreamError(f"a stream event that isn't JSON: {e}") from None
        if isinstance(data, dict) and data.get("error"):
            raise StreamError(f"an error in the stream: {json.dumps(data['error'], ensure_ascii=False)[:200]}")
        choices = data.get("choices") if isinstance(data, dict) else None
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta")
        if delta is None:
            finish = choice.get("finish_reason", finish)
            continue
        piece = delta.get("content")
        if piece:
            content += piece
        for k in ("reasoning", "reasoning_content"):
            if isinstance(delta.get(k), str):
                reasoning += delta[k]
                break
        for tc in delta.get("tool_calls") or []:
            idx = tc.get("index", 0) or 0
            b = builders.setdefault(idx, {"id": None, "name": None, "arguments": ""})
            if tc.get("id"):
                b["id"] = tc["id"]
            fn = tc.get("function")
            if fn is not None:
                if fn.get("name"):
                    b["name"] = fn["name"]
                if fn.get("arguments"):
                    b["arguments"] = (b["arguments"] or "") + fn["arguments"]
        finish = choice.get("finish_reason")
    calls = [{"id": b["id"] or "tool_call", "name": b["name"], "arguments": b["arguments"] or "{}"}
             for b in builders.values() if b["name"]]
    return Reply(content or None, calls, reasoning, finish)


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response (spec §14): Vanna's text and its calls with their ids. Each call's arguments are what
    Vanna made of the text (vanna_arguments: an object, or one wrapped around what wasn't), and `raw` is that dict as
    json.dumps writes it, which `python_dumps` gives back unchanged."""
    out: dict[str, Any] = {"text": reply.content or ""}
    if reply.reasoning:
        out["reasoning"] = reply.reasoning
    calls = []
    for c in reply.calls:
        args = vtools.vanna_arguments(c["arguments"])
        raw = json.dumps(args)
        call: dict[str, Any] = {"tool": c["name"], "call_id": c["id"]}
        try:
            call["args"], call["raw"] = parse_json(raw), raw
        except ValueError as e:   # JSON Python writes but Fausth can't hold (NaN, Infinity)
            call["malformed"], call["parse_error"] = raw, str(e)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.finish:
        out["finish"] = reply.finish
    return out
