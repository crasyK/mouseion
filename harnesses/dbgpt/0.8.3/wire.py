"""DB-GPT 0.8.3's wire: the `proxy/openai` model worker (model/proxy/llms/chatgpt.py, OpenAILLMClient) through the
OpenAI SDK 1.74.0's AsyncOpenAI and httpx (the image's uv.lock), streaming (research/dbgpt-versions/request-assembly.md).

The body: `chat.completions.create(messages=…, **payload)` with the payload `_build_request` makes for a native
function-calling turn (model, max_tokens, stream, temperature, tool_choice, tools), which the SDK writes in its own
parameter order (messages, model, max_tokens, stream, temperature, tool_choice, tools) and httpx serialises
compactly with non-ASCII as is. `max_tokens` is the agent's `max_new_tokens` (`_agentic_max_new_tokens`:
max(8000 from the UI's body, 16384)), `temperature` the UI's 0.6, `tool_choice` "auto"; no reasoning effort, no
stream_options. Messages are `{role, content}`: the system prompt, then the agent's messages with DB-GPT's roles
mapped (human → user, ai → assistant). The tools are `_build_openai_tools`' array (every tool's parameters with the
optional `intention` and `thought` added).

The answer: generate_stream_v1 joins the `content` deltas (None skipped) and merges `tool_calls` deltas by index
(an id or a name overwrites, argument pieces are joined; missing indexes become empty calls); `reasoning_content` is
read where a delta has it (OpenRouter's `reasoning` and `reasoning_details` are not), so GLM's reasoning never reaches
DB-GPT. A stream with no text, no reasoning content and no calls yields nothing: the worker answers "LLM generate
stream is null!", an LLMChatError, and `_thinking_native` sends the same request again after 10 s, three tries in
all.

Ported from DB-GPT 0.8.3 (MIT License, Copyright (c) 2023 magic.chen).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import sse  # noqa: E402
from mouseion_lib.chat import dumps  # noqa: E402,F401  (compact JSON, non-ASCII as is)


@dataclass
class WireConfig:
    model: str
    max_tokens: int = 16_384
    temperature: float = 0.6


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    for m in request["messages"]:
        if m["role"] not in ("user", "assistant"):
            raise ValueError(f"DB-GPT sends no {m['role']!r} message")
        if m.get("tool_calls"):
            raise ValueError("DB-GPT's history has no assistant tool calls")
        messages.append({"role": m["role"], "content": m.get("text") or ""})
    b: dict[str, Any] = {"messages": messages, "model": cfg.model, "max_tokens": cfg.max_tokens, "stream": True,
                         "temperature": cfg.temperature, "tool_choice": "auto"}
    b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                    "parameters": t["input"]}} for t in request["tools"]]
    return b


def retried_by_sdk(status: int | None) -> bool:
    """The SDK's _should_retry (max_retries 2): no answer, 408, 409, 429, >= 500."""
    return not status or status in (408, 409, 429) or status >= 500


class StreamError(Exception):
    """A chunk the SDK raises on (an `error` member, data that isn't JSON)."""


@dataclass
class Reply:
    text: str
    calls: list[dict[str, Any]] = field(default_factory=list)   # {id, name, arguments} as DB-GPT keeps them
    reasoning: str = ""                                          # OpenRouter's, for the log only
    finish: str | None = None

    @property
    def null(self) -> bool:
        """Nothing DB-GPT reads: no text, no reasoning_content, no calls."""
        return not self.text and not self.calls


def parse_stream(text: str) -> Reply:
    content = ""
    acc: list[dict[str, Any]] = []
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
        ch = choices[0]
        finish = ch.get("finish_reason") or finish
        d = ch.get("delta")
        if d is None:
            continue
        if isinstance(d.get("reasoning_content"), str):
            raise StreamError("a reasoning_content delta (DB-GPT would read it; not rebuilt)")
        if isinstance(d.get("reasoning"), str):
            reasoning += d["reasoning"]
        if d.get("content") is not None:
            content += d["content"]
        for tc in d.get("tool_calls") or []:
            idx = int(tc.get("index", 0) or 0)
            while len(acc) <= idx:
                acc.append({"id": None, "name": "", "arguments": ""})
            e = acc[idx]
            if tc.get("id"):
                e["id"] = tc["id"]
            fn = tc.get("function")
            if fn is not None:
                if fn.get("name"):
                    e["name"] = fn["name"]
                a = fn.get("arguments") or ""
                if isinstance(a, dict):
                    a = json.dumps(a, ensure_ascii=False)
                e["arguments"] += a
    return Reply(content, acc, reasoning, finish)


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response: DB-GPT's text and its calls (the post_response hook answers every reply, so the engine
    never runs them)."""
    out: dict[str, Any] = {"text": reply.text}
    if reply.reasoning:
        out["reasoning"] = reply.reasoning
    calls = []
    for i, c in enumerate(reply.calls):
        call: dict[str, Any] = {"tool": c["name"], "call_id": c["id"] or f"call_{i}"}
        try:
            call["args"] = json.loads(c["arguments"] or "{}")
            call["raw"] = c["arguments"]
        except ValueError as e:
            call["malformed"], call["parse_error"] = c["arguments"], str(e)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.finish:
        out["finish"] = reply.finish
    return out
