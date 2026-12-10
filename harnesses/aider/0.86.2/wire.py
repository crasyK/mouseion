"""Aider 0.86.2's wire: the request bodies litellm 1.81.10 + openai 2.20.0 write for it, and how Aider reads the
answers (its stream parser in Coder.show_send_output_stream, simple_send_with_retries for side requests).

Bodies (research/aider-versions/request-assembly.md §2): plain {"role","content"} messages, compact JSON, UTF-8,
non-ASCII as is, keys in litellm's order, `extra_body` (the reasoning effort, with
--no-check-model-accepts-settings) last:
    main:        {"messages","model","stream":true,"temperature":0[,"reasoning_effort"]}
    commit/summary: {"messages","model","temperature":0[,"reasoning_effort"]}

Replies: a main reply is streamed; Aider folds `reasoning_content` deltas into the text inside a
private tag, closes it at the first content, cuts the tagged part out again and strips the rest; tool-call deltas
are ignored; a chunk with finish_reason "length" stops the stream at once (FinishReasonLength). A side reply's
`choices[0].message.content` is used as it is (None when null; the model has no reasoning tag, so nothing is cut).

Ported from Aider 0.86.2 (Apache-2.0, Copyright Paul Gauthier).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from tools import REASONING_TAG, remove_reasoning_content


@dataclass
class WireConfig:
    model: str  # as the body names it (litellm strips "openai/")
    effort: str = ""  # reasoning_effort, "" when Aider drops it


def dumps(body: dict[str, Any]) -> str:
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False)


def messages(request: dict[str, Any]) -> list[dict[str, str]]:
    """The engine's neutral request as Aider's message list: the system message, then each message's text."""
    out = [{"role": "system", "content": request["system"]}]
    for m in request["messages"]:
        if m["role"] not in ("user", "assistant") or m.get("tool_calls"):
            raise ValueError(f"Aider sends only user and assistant texts, not {m['role']}")
        out.append({"role": m["role"], "content": m["text"]})
    return out


def body(request: dict[str, Any], cfg: WireConfig, stream: bool) -> dict[str, Any]:
    b: dict[str, Any] = {"messages": messages(request), "model": cfg.model}
    if stream:
        b["stream"] = True
    b["temperature"] = 0
    if cfg.effort:
        b["reasoning_effort"] = cfg.effort
    return b


@dataclass
class Reply:
    text: str = ""  # Aider's partial_response_content after remove_reasoning_content: what it keeps
    reasoning: str = ""  # the reasoning deltas, joined (shown, never sent back)
    finish: str = ""
    length: bool = False  # FinishReasonLength
    received: bool = False  # Aider's received_content ("Empty response received from LLM" when False)
    raw: str = ""  # the accumulated text before the clean-up
    chunks: int = 0
    ignored_tool_calls: int = 0
    notes: list[str] = field(default_factory=list)


def _events(resp_text: str) -> list[Any]:
    """The `data:` events of an event stream, as the OpenAI SDK's SSE decoder joins them."""
    out, data = [], []
    for line in resp_text.replace("\r\n", "\n").split("\n"):
        if line == "":
            if data:
                out.append("\n".join(data))
                data = []
            continue
        if line.startswith(":"):
            continue
        name, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if name == "data":
            data.append(value)
    if data:
        out.append("\n".join(data))
    events = []
    for d in out:
        if d.startswith("[DONE]"):
            break
        events.append(json.loads(d))
    return events


def parse_stream(resp_text: str) -> Reply:
    """Coder.show_send_output_stream + the finally block of send_message, on the chunks LiteLLM passes on."""
    r = Reply()
    got_reasoning = ended_reasoning = False
    text = ""
    for ev in _events(resp_text):
        choices = ev.get("choices") or []
        if not choices:
            continue
        r.chunks += 1
        ch = choices[0]
        if ch.get("finish_reason"):
            r.finish = ch["finish_reason"]
        if ch.get("finish_reason") == "length":
            r.length = True
            break
        delta = ch.get("delta") or {}
        if delta.get("tool_calls"):
            r.ignored_tool_calls += 1
        piece = ""
        # litellm 1.81.10 hands Aider `reasoning_content` only: a delta's `reasoning` never reaches it (checked: the
        # static check's reasoning-key scenario is an empty reply), so Aider's fallback to `delta.reasoning` sees None.
        reasoning = delta.get("reasoning_content")
        if reasoning:
            if not got_reasoning:
                piece += f"<{REASONING_TAG}>\n\n"
            piece += reasoning
            r.reasoning += reasoning
            got_reasoning = True
            r.received = True
        content = delta.get("content")
        if content:
            if got_reasoning and not ended_reasoning:
                piece += f"\n\n</{REASONING_TAG}>\n\n"
                ended_reasoning = True
            piece += content
            r.received = True
        text += piece
    r.raw = text
    r.text = remove_reasoning_content(text)
    return r


def parse_json(resp_text: str) -> str | None:
    """simple_send_with_retries: choices[0].message.content (None without choices or content)."""
    try:
        j = json.loads(resp_text)
    except ValueError:
        return None
    choices = j.get("choices") or []
    if not choices:
        return None
    return (choices[0].get("message") or {}).get("content")
