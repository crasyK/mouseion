"""Chat Completions, the API KIT serves and most entries speak: the streamed answer accumulated, an unstreamed one,
the tool results a recorded request carries, tool declarations and the body as an SDK writes it.

Quirks stay options (`reasoning_fields`) or stay in the entry (a reader that holds text back, drops nameless calls,
repairs arguments while streaming: those are the harness's own).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import sse

REASONING_FIELDS = ("reasoning_content", "reasoning", "reasoning_text")


@dataclass
class Call:
    index: int
    id: str = ""
    name: str = ""
    arguments: str = ""   # the argument text as streamed, joined


@dataclass
class Reply:
    text: str = ""
    reasoning: str = ""
    reasoning_field: str | None = None   # the field reasoning first came in
    calls: list[Call] = field(default_factory=list)
    finish: str | None = None            # the last finish_reason
    usage: dict[str, Any] | None = None  # the last usage object
    model: str | None = None             # the first chunk's model
    id: str | None = None                # the first chunk's id
    done: bool = False                   # `[DONE]` came
    chunks: int = 0


def accumulate(chunks: Iterable[dict[str, Any]], *, reasoning_fields: tuple[str, ...] = REASONING_FIELDS) -> Reply:
    """Chunks to a reply: content joined, reasoning from the first of `reasoning_fields` a delta carries (non-empty),
    calls by `index` (id and name from the first delta that has them, arguments joined), the last finish reason and
    usage (top level or inside the choice)."""
    out = Reply()
    slots: dict[int, Call] = {}
    for chunk in chunks:
        out.chunks += 1
        if out.model is None and isinstance(chunk.get("model"), str):
            out.model = chunk["model"]
        if out.id is None and isinstance(chunk.get("id"), str):
            out.id = chunk["id"]
        choices = chunk.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        usage = chunk.get("usage") or (choice or {}).get("usage")
        if isinstance(usage, dict):
            out.usage = usage
        if not isinstance(choice, dict):
            continue
        if isinstance(choice.get("finish_reason"), str):
            out.finish = choice["finish_reason"]
        delta = choice.get("delta") or {}
        for f in reasoning_fields:
            v = delta.get(f)
            if isinstance(v, str) and v:
                out.reasoning_field = out.reasoning_field or f
                out.reasoning += v
                break
        if isinstance(delta.get("content"), str):
            out.text += delta["content"]
        for tc in delta.get("tool_calls") or []:
            i = int(tc.get("index") or 0)
            slot = slots.setdefault(i, Call(i))
            if not slot.id and isinstance(tc.get("id"), str):
                slot.id = tc["id"]
            fn = tc.get("function") or {}
            if not slot.name and isinstance(fn.get("name"), str):
                slot.name = fn["name"]
            if isinstance(fn.get("arguments"), str):
                slot.arguments += fn["arguments"]
    out.calls = [slots[i] for i in sorted(slots)]
    return out


def parse_stream(text: str, **options: Any) -> Reply:
    """A streamed answer's body (server-sent events) to a reply."""
    objs, done = sse.objects(text)
    reply = accumulate(objs, **options)
    reply.done = done
    return reply


@dataclass
class Plain:
    """An unstreamed answer: `choices[0].message` as sent, its finish reason and usage."""
    message: dict[str, Any]
    finish: str | None
    usage: dict[str, Any] | None
    body: dict[str, Any]


def parse_plain(text: str) -> Plain:
    body = json.loads(text)
    choice = body["choices"][0]
    usage = body.get("usage")
    return Plain(choice["message"], choice.get("finish_reason"), usage if isinstance(usage, dict) else None, body)


def tool_result(body: dict[str, Any] | None, call_id: str) -> Any:
    """The `content` of the tool message answering `call_id` in a recorded request body, or None."""
    for m in (body or {}).get("messages", []):
        if m.get("role") == "tool" and m.get("tool_call_id") == call_id:
            return m.get("content")
    return None


def tools(request_tools: list[dict[str, Any]], **extra: Any) -> list[dict[str, Any]]:
    """The neutral request's tools as Chat Completions declarations, `extra` members after `parameters` (`strict`)."""
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input"], **extra}} for t in request_tools]


def dumps(body: Any, *, ascii: bool = False, compact: bool = True) -> str:
    """The body as JSON: compact (`,` `:`) as the OpenAI SDKs and httpx write it, or Python's default separators;
    non-ASCII kept unless `ascii`."""
    return json.dumps(body, ensure_ascii=ascii, separators=(",", ":") if compact else None)
