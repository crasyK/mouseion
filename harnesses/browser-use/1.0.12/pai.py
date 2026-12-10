"""The run's history as Pydantic AI 2.66.0 holds it (ModelRequest / ModelResponse and their parts), mirrored by the
host from the engine's events, and the three views browser-use 1.0.12 takes of it:
- `plain`: agent/loop.py `_plain`, the JSON the compaction summary request and the judge's trace quote;
- `pi`: `_pi`, bu-pi's message form, whose JSON length is the compaction trigger (`chars`) and whose content length
  is its token estimate (`estimate`);
- the grouping into requests and responses, which decides where a compaction cuts (`starts`).

The engine's conversation holds the same text, but not Pydantic AI's grouping (a request is a response's tool returns
plus any user prompt enqueued before the next request), its part kinds (a retried tool return, retry feedback), the
structured content of a tool return (python's list) or a response's usage and id; so the host keeps this mirror and
the wire is still rendered from the engine's request (wire.py). NOTES.md gap 7.

Ported from browser-use 1.0.12 agent/loop.py (MIT, Copyright (c) 2024 Gregor Zunic).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

TIMESTAMP_MS = 1_796_000_000_000  # any 13-digit time: _pi's timestamps count only by their length


@dataclass
class Part:
    kind: str                     # user-prompt | tool-return | retry-feedback | text | thinking | tool-call
    content: Any = None           # str, or a tool return's structured content (python's list, a validation list)
    tool_name: str | None = None
    call_id: str | None = None
    args: str | None = None       # a tool call's argument text as the model sent it
    outcome: str = "success"      # a tool return's: success | retried
    wire: str | None = None       # a retry-feedback part's text as the model sees it (the framed note)


@dataclass
class Message:
    kind: str                                   # request | response
    parts: list[Part] = field(default_factory=list)
    model: str = ""                             # a response's model name (the reply's `model`)
    response_id: str = ""
    usage: dict[str, int] = field(default_factory=dict)   # input, output, cache_read
    finish: str | None = None                   # Pydantic AI's finish reason (stop, length, tool_call, …)
    provider: str = "openai"
    thinking_field: str = ""                    # the reply field a response's thinking came in


def response_of(reply: dict[str, Any], provider: str = "openai") -> Message:
    """OpenAIChatModel._process_response for a non-streamed Chat Completions body: thinking (reasoning_content),
    text, tool calls; usage and finish reason as Pydantic AI maps them."""
    choice = reply["choices"][0]
    msg = choice["message"]
    parts: list[Part] = []
    field_name = ""
    for f in ("reasoning", "reasoning_content"):
        if isinstance(msg.get(f), str) and msg[f]:
            parts.append(Part("thinking", msg[f]))
            field_name = f
            break
    if msg.get("content"):
        parts.append(Part("text", msg["content"]))
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        parts.append(Part("tool-call", tool_name=fn.get("name"), call_id=tc.get("id"), args=fn.get("arguments")))
    u = reply.get("usage") or {}
    usage = {"input": int(u.get("prompt_tokens") or 0), "output": int(u.get("completion_tokens") or 0),
             "cache_read": int(((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)}
    finish = {"stop": "stop", "length": "length", "tool_calls": "tool_call", "content_filter": "content_filter",
              "function_call": "tool_call"}.get(choice.get("finish_reason") or "")
    return Message("response", parts, reply.get("model") or "", reply.get("id") or "", usage, finish, provider,
                   field_name)


# ---------------------------------------------------------------- _plain

def plain(messages: list[Message]) -> list[dict[str, Any]]:
    """loop._plain: kind, parts (no system prompt, no thinking), each with part_kind and tool_name, tool_call_id,
    content, args where set."""
    out = []
    for m in messages:
        parts = []
        for p in m.parts:
            if p.kind == "thinking":
                continue
            d: dict[str, Any] = {"part_kind": p.kind}
            for k, v in (("tool_name", p.tool_name), ("tool_call_id", p.call_id), ("content", p.content),
                         ("args", p.args)):
                if v is not None:
                    d[k] = v
            parts.append(d)
        out.append({"kind": m.kind, "parts": parts})
    return out


# ---------------------------------------------------------------- _pi, _chars, _estimate

def _js(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _error_text(p: Part) -> str:
    """ToolReturnPart.model_response_str() of a retried return: {"error": …} as tool_return_ta.dump_json writes it."""
    from tools import to_json
    return to_json({"error": p.content})


def _args_dict(raw: str | None) -> dict[str, Any]:
    from tools import args_as_dict
    return args_as_dict(raw or "")


def pi(messages: list[Message]) -> list[dict[str, Any]]:
    """loop._pi: the messages as bu-pi holds them."""
    def blocks(content: Any) -> list[dict[str, Any]]:
        items = content if isinstance(content, list) else [content]
        from tools import to_json
        return [{"type": "text", "text": c if isinstance(c, str) else to_json(c)} for c in items]

    out: list[dict[str, Any]] = []
    for m in messages:
        if m.kind == "response":
            content: list[dict[str, Any]] = []
            calls = False
            for p in m.parts:
                if p.kind == "text":
                    content.append({"type": "text", "text": p.content})
                elif p.kind == "thinking":
                    content.append({"type": "thinking", "thinking": p.content})
                elif p.kind == "tool-call":
                    calls = True
                    content.append({"type": "toolCall", "id": p.call_id, "name": p.tool_name,
                                    "arguments": _args_dict(p.args)})
            u = m.usage
            out.append({
                "role": "assistant", "content": content, "api": m.provider, "provider": m.provider, "model": m.model,
                **({"responseId": m.response_id} if m.response_id else {}),
                "usage": {"input": max(u.get("input", 0) - u.get("cache_read", 0), 0), "output": u.get("output", 0),
                          "cacheRead": u.get("cache_read", 0), "cacheWrite": 0,
                          "totalTokens": u.get("input", 0) + u.get("output", 0),
                          "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "total": 0}},
                "stopReason": "toolUse" if calls else "length" if m.finish == "length" else "stop",
                "timestamp": TIMESTAMP_MS})
            continue
        for p in m.parts:
            if p.kind == "user-prompt":
                out.append({"role": "user", "content": p.content if isinstance(p.content, str) else blocks(p.content),
                            "timestamp": TIMESTAMP_MS})
            elif p.kind == "tool-return":
                error = p.outcome != "success"
                out.append({"role": "toolResult", "toolCallId": p.call_id, "toolName": p.tool_name,
                            "content": blocks(_error_text(p) if error else p.content), "isError": error,
                            "timestamp": TIMESTAMP_MS})
            elif p.kind == "retry-feedback":
                out.append({"role": "user", "content": p.wire, "timestamp": TIMESTAMP_MS})
    return out


def chars(messages: list[Message]) -> int:
    """bu-pi contextChars: the length of JSON.stringify of the messages."""
    return len(_js(pi(messages)))


def estimate(messages: list[Message]) -> int:
    """pi-coding-agent estimateTokens, summed: content characters / 4 per message (rounded up)."""
    total = 0
    for m in pi(messages):
        content = m["content"]
        if isinstance(content, str):
            n = len(content)
        else:
            n = 0
            for b in content:
                if b["type"] == "toolCall":
                    n += len(b["name"]) + len(_js(b["arguments"]))
                else:
                    n += len(b.get("text") or b.get("thinking") or "")
        total += -(-n // 4)
    return total


# ---------------------------------------------------------------- the run's history and its checkpoint

@dataclass
class History:
    """Session.messages and the Compaction state (checkpoint, covered, usage_after)."""
    messages: list[Message] = field(default_factory=list)
    checkpoint: Message | None = None
    covered: int = 0
    usage_after: int = 0

    def projected(self) -> list[Message]:
        """loop._projected: what a request sends."""
        return [self.checkpoint, *self.messages[self.covered:]] if self.checkpoint else list(self.messages)

    def request(self) -> Message:
        """The request being built (tool returns and enqueued prompts go there), opened when the last is a response."""
        if not self.messages or self.messages[-1].kind == "response":
            self.messages.append(Message("request"))
        return self.messages[-1]

    def tokens(self, fixed: int) -> int:
        """loop._tokens: the last response's context plus the estimate after it, at least the request's estimate."""
        est = estimate(self.projected()) + -(-fixed // 4)
        for i in range(len(self.messages) - 1, self.usage_after - 1, -1):
            m = self.messages[i]
            total = m.usage.get("input", 0) + m.usage.get("output", 0)
            if m.kind == "response" and m.finish != "error" and total > 0:
                return max(est, total + estimate(self.messages[i + 1:]))
        return est

    def starts(self) -> list[int]:
        return [i for i, m in enumerate(self.messages) if m.kind == "response" and i >= self.covered]
