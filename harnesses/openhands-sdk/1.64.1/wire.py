"""OpenHands SDK 1.64.1's Chat Completions wire as Harbor 0.27.0 runs it (LiteLLM 1.108.18, OpenAI SDK 2.54.0): the
request body from the engine's neutral request, and the reply as the SDK reads it.

Ported from openhands-sdk 1.64.1 (MIT License, Copyright (c) 2026 OpenHands contributors; notice in harness.yaml):
llm/message.py (Message.to_chat_dict, the list serializer, _remove_content_if_empty), event/base.py
(events_to_messages: consecutive action events of one response are one assistant message, consecutive plain user
messages one message), agent/agent.py (the order in which a reply's events are written: a failed call's error at once,
the results of the calls that run after all of them), utils/truncate.py (maybe_truncate); LiteLLM's
extract_reasoning_content. Research: research/openhands-versions/request-assembly.md.

The bytes: `json.dumps(body, separators=(",", ":"), ensure_ascii=False)` (httpx through the OpenAI SDK), keys
`model, messages, max_completion_tokens, tools, [reasoning_effort,] prompt_cache_key`. Every content is a list of
text parts with blank parts dropped; an assistant message with calls and no text has no `content`; a message left
with no parts has `content: ""`.

What the engine's request doesn't carry and the host does (`Notes`, NOTES.md gaps 1-5): each call's SDK outcome
(tools.Outcome: the name and argument text later requests show, the tool message's name and text for a failed
call), the provider's call ids, and each result's text parts. Where the engine's request and the host's record differ,
the record is sent and the difference is counted as a stand-in (`Notes.stand_ins`), so a replay report shows every
place the wire, not the file, decided a token.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from fausth.values import canonical, parse_json

import tools

TOOL_TEXT_LIMIT = 50_000  # utils/truncate.py DEFAULT_TEXT_CONTENT_LIMIT, applied to tool texts when serialised
TRUNCATE_NOTICE = ("<response clipped><NOTE>Due to the max output limit, only part of the full response has been "
                   "shown to you.</NOTE>")
_THINK = re.compile(r"<(?:think|thinking|budget:thinking)>(.*?)</(?:think|thinking|budget:thinking)>(.*)", re.S)


def dumps(body: Any) -> str:
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def maybe_truncate(text: str, limit: int = TOOL_TEXT_LIMIT) -> str:
    """utils/truncate.py maybe_truncate without a save directory: head and tail around the notice."""
    if not text or len(text) <= limit:
        return text
    if len(TRUNCATE_NOTICE) >= limit:
        return TRUNCATE_NOTICE[:limit]
    available = limit - len(TRUNCATE_NOTICE)
    half = available // 2
    head = half + available % 2
    return text[:head] + TRUNCATE_NOTICE + (text[-half:] if half else "")


# ---------------------------------------------------------------- the reply

@dataclass
class Reply:
    content: str | None
    reasoning: str | None
    calls: list[dict[str, str]]       # {id, name, arguments} in order (function calls only)
    finish: str | None
    usage: dict[str, Any] | None


def parse_reply(text: str) -> Reply:
    """An unstreamed Chat Completions answer as LiteLLM and Message.from_llm_chat_message read it: reasoning from
    `reasoning_content`, else `reasoning`, else a leading <think> block of the text; tool calls of type function."""
    obj = json.loads(text)
    choice = obj["choices"][0]
    m = choice.get("message") or {}
    content = m.get("content")
    if "reasoning_content" in m:
        reasoning = m["reasoning_content"]
    elif "reasoning" in m:
        reasoning = m["reasoning"]
    elif isinstance(content, str) and content:
        hit = _THINK.match(content)
        reasoning, content = (hit.group(1), hit.group(2)) if hit else (None, content)
    else:
        reasoning = None
    calls = [{"id": c.get("id"), "name": (c.get("function") or {}).get("name"),
              "arguments": (c.get("function") or {}).get("arguments")}
             for c in (m.get("tool_calls") or []) if c.get("type", "function") == "function"]
    return Reply(content if isinstance(content, str) else None, reasoning if isinstance(reasoning, str) else None,
                 calls, choice.get("finish_reason"), obj.get("usage"))


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response (§14): text, reasoning, the calls with the provider's ids and raw text; a text that
    isn't JSON is `malformed` (its parse error is the SDK's, given by the host through the hooks)."""
    out: dict[str, Any] = {"text": reply.content or ""}
    if reply.reasoning is not None:
        out["reasoning"] = reply.reasoning
    calls = []
    for c in reply.calls:
        call: dict[str, Any] = {"tool": c["name"], "call_id": c["id"]}
        raw = c["arguments"] if isinstance(c["arguments"], str) else ""
        try:
            call["args"], call["raw"] = parse_json(raw), raw
        except ValueError as e:
            call["malformed"], call["parse_error"] = raw, str(e)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.usage is not None:
        out["usage"] = reply.usage
    if reply.finish is not None:
        out["finish"] = reply.finish
    return out


# ---------------------------------------------------------------- the request

@dataclass
class WireConfig:
    model: str                       # the request's `model` (LiteLLM drops `openai/`)
    cache_key: str                   # prompt_cache_key: the conversation id (a uuid4 per run)
    effort: str | None = None        # reasoning_effort, sent only with capability_overrides (decision 18)
    max_tokens: int = 16384          # max_completion_tokens: DEFAULT_MAX_OUTPUT_TOKENS_CAP for an unknown model


@dataclass
class Notes:
    """The host's record, by the engine's call id."""
    outcomes: dict[str, tools.Outcome] = field(default_factory=dict)
    provider_ids: dict[str, str] = field(default_factory=dict)
    parts: dict[str, list[str]] = field(default_factory=dict)   # an executed call's result as text parts
    stand_ins: list[str] = field(default_factory=list)          # where the record overrode the engine's request


def _serialise(role: str, texts: list[str], **extra: Any) -> dict[str, Any]:
    """Message.to_chat_dict with the list serializer (no caching, no vision, native calls)."""
    if role == "tool":
        texts = [maybe_truncate(t) for t in texts]
    content: Any = [{"type": "text", "text": t} for t in texts if t.strip()]
    d: dict[str, Any] = {"content": content, "role": role}
    if role == "assistant" and extra.get("tool_calls"):
        d["tool_calls"] = extra["tool_calls"]
        if not content:
            d.pop("content")
    elif content == []:
        d["content"] = ""
    if role == "tool":
        d["tool_call_id"] = extra["tool_call_id"]
        d["name"] = extra["name"]
    return d


def _shown(c: dict[str, Any]) -> str:
    return c["args_text"] if "args_text" in c else canonical(c["args"])


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    msgs = request["messages"]
    # The system message: the prompt and the session's `system` context messages as its parts (NOTES.md gap 1).
    system_texts = [request["system"]]
    i = 0
    while i < len(msgs) and msgs[i]["role"] in ("system", "developer"):
        system_texts += msgs[i].get("parts", [msgs[i]["text"]])
        i += 1
    items: list[dict[str, Any]] = [{"role": "system", "texts": system_texts}]

    def user(texts: list[str]) -> None:
        last = items[-1]
        if last["role"] == "user":  # events_to_messages: consecutive plain user messages are one message
            last["texts"] = last["texts"] + texts
        else:
            items.append({"role": "user", "texts": list(texts)})

    while i < len(msgs):
        m = msgs[i]
        if m["role"] == "user":
            user([m["text"]])
            i += 1
            continue
        if m["role"] == "tool":
            raise ValueError("a tool message without its assistant message")
        calls = m.get("tool_calls") or []
        j = i + 1
        results: dict[str, dict[str, Any]] = {}
        while j < len(msgs) and msgs[j]["role"] == "tool":
            results[msgs[j]["call_id"]] = msgs[j]
            j += 1
        if not calls:
            items.append({"role": "assistant", "texts": [m.get("text", "")]})
            i = j
            continue
        # The reply's events in the SDK's order: per call its action event (and a failed call's error at once), then
        # the results of the calls that ran; consecutive action events form one assistant message.
        events: list[tuple[str, dict[str, Any]]] = []
        ran: list[dict[str, Any]] = []
        for k, c in enumerate(calls):
            o = notes.outcomes.get(c["call_id"])
            if o is None:
                raise ValueError(f"no host record for call {c['call_id']}")
            pid = notes.provider_ids.get(c["call_id"], c["call_id"])
            name, text = c["tool"], _shown(c)
            if name != o.shown_name:
                notes.stand_ins.append(f"call {pid}: name {name!r} sent as {o.shown_name!r}")
                name = o.shown_name
            if text != o.shown_args:
                notes.stand_ins.append(f"call {pid}: argument text {text[:60]!r} sent as {o.shown_args[:60]!r}")
                text = o.shown_args
            tc = {"id": pid, "type": "function", "function": {"name": name, "arguments": text}}
            events.append(("action", {"call": tc, "thought": m.get("text", "") if k == 0 else ""}))
            r = results.get(c["call_id"])
            if o.status != "ok":
                if r is None:
                    continue  # the run ended before this call's result (finish, end)
                body = r["text"]
                if body != o.error:
                    notes.stand_ins.append(f"call {pid}: error text {body[:60]!r} sent as {o.error[:60]!r}")
                    body = o.error
                events.append(("result", {"id": pid, "name": o.msg_name, "texts": [body]}))
            elif r is not None:
                ran.append({"id": pid, "name": o.msg_name, "r": r, "cid": c["call_id"]})
        for x in ran:
            parts = notes.parts.get(x["cid"])
            texts = parts if parts is not None and "".join(parts) == x["r"]["text"] else [x["r"]["text"]]
            events.append(("result", {"id": x["id"], "name": x["name"], "texts": texts}))
        group: dict[str, Any] | None = None
        for kind, e in events:
            if kind == "action":
                if group is None:
                    group = {"role": "assistant", "texts": [e["thought"]], "tool_calls": []}
                    items.append(group)
                group["tool_calls"].append(e["call"])
            else:
                group = None
                items.append({"role": "tool", "texts": e["texts"], "tool_call_id": e["id"], "name": e["name"]})
        i = j
    out = []
    for it in items:
        extra = {k: v for k, v in it.items() if k not in ("role", "texts")}
        out.append(_serialise(it["role"], it["texts"], **extra))
    body: dict[str, Any] = {"model": cfg.model, "messages": out, "max_completion_tokens": cfg.max_tokens,
                            "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                                         "parameters": t["input"]}}
                                      for t in request["tools"]]}
    if cfg.effort:
        body["reasoning_effort"] = cfg.effort
    body["prompt_cache_key"] = cfg.cache_key
    return body
