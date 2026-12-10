"""browser-use 1.0.12's wire with `ChatOpenAI(model, base_url=<not OpenAI's>)`: Pydantic AI 2.66.0's OpenAIChatModel
(compatible profile) through the OpenAI SDK 3.66.0 and httpx2 2.18.1, one unstreamed Chat Completions request per
step, `POST <base_url>/chat/completions`.

Ported from pydantic-ai 2.66.0 (MIT, Copyright (c) Pydantic Services Inc.: models/openai.py `_map_messages`,
`_MapModelResponseContext`, `_process_response`, `_process_thinking`) and browser-use 1.0.12 (MIT, Copyright (c) 2024
Gregor Zunic: agent/loop.py BrowserLoop, judge.py). Research: research/browser-use-versions/request-assembly.md.

The body, as the SDK writes it: compact JSON, non-ASCII as is, members `model`, `stream` (false), `messages`,
`max_completion_tokens` (a summary request), `reasoning_effort` (when set), `tool_choice`, `tools` (none on a summary
request). The headers (`user-agent: pydantic-ai/2.66.0`, the SDK's `x-stainless-*`, `x-stainless-retry-count` 0-2
on the SDK's own re-sends) are not compared by a replay (the proxy keeps them; NOTES.md gap 10).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import chat  # noqa: E402

import pai  # noqa: E402
import tools  # noqa: E402


def dumps(body: Any) -> str:
    """The OpenAI SDK 3.66.0's body: compact, UTF-8 as is."""
    return chat.dumps(body)


# ---------------------------------------------------------------- the reply

THINKING_FIELDS = ("reasoning", "reasoning_content")  # _process_thinking's order (no custom field in the profile)


@dataclass
class Reply:
    body: dict[str, Any]          # the whole answer
    message: dict[str, Any]       # choices[0].message
    response: pai.Message         # Pydantic AI's ModelResponse of it


def parse_reply(text: str) -> Reply:
    body = json.loads(text)
    msg = body["choices"][0]["message"]
    content = msg.get("content")
    if isinstance(content, str) and ("<think>" in content or "</think>" in content):
        raise tools.Unported("thinking tags in the reply's text (split_content_into_text_and_thinking)")
    return Reply(body, msg, pai.response_of(body))


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response: Pydantic AI's text and thinking, the calls with the provider's ids and argument text.
    A call whose text isn't a JSON object is `malformed` (pydantic-ai answers it with its validation error)."""
    r = reply.response
    out: dict[str, Any] = {"text": "\n\n".join(p.content for p in r.parts if p.kind == "text")}
    thinking = [p.content for p in r.parts if p.kind == "thinking"]
    if thinking:
        out["reasoning"] = "\n\n".join(thinking)
    calls = []
    for p in r.parts:
        if p.kind != "tool-call":
            continue
        call: dict[str, Any] = {"tool": p.tool_name or "", "call_id": p.call_id}
        raw = p.args or ""
        try:
            v = json.loads(raw) if raw else {}
        except ValueError as e:
            v, err = None, str(e)
        else:
            err = "not an object"
        if isinstance(v, dict):
            call["args"], call["raw"] = v, raw
        else:
            call["malformed"], call["parse_error"] = raw, err
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    u = reply.body.get("usage")
    if isinstance(u, dict):
        out["usage"] = u
    out["finish"] = reply.body["choices"][0].get("finish_reason") or "stop"
    return out


# ---------------------------------------------------------------- messages

def assistant(r: pai.Message) -> dict[str, Any] | None:
    """_MapModelResponseContext.map_assistant_message for a response of this provider: the thinking in its own
    field (the field it came in), `content` (texts joined with a blank line, or null), the calls with
    `args_as_json_str` (pydantic_core.to_json of the parsed arguments, or {"INVALID_JSON": …}). None when the
    response has neither text nor calls (it is not sent)."""
    texts = [p.content for p in r.parts if p.kind == "text"]
    calls = [p for p in r.parts if p.kind == "tool-call"]
    if not texts and not calls:
        return None
    m: dict[str, Any] = {"role": "assistant"}
    thinking = [p.content for p in r.parts if p.kind == "thinking"]
    if thinking:
        m[r_field(r)] = "\n\n".join(thinking)
    m["content"] = "\n\n".join(texts) if texts else None
    if calls:
        m["tool_calls"] = [{"id": p.call_id, "type": "function",
                            "function": {"name": p.tool_name, "arguments": tools.args_as_json_str(p.args or "")}}
                           for p in calls]
    return m


def r_field(r: pai.Message) -> str:
    """The field the thinking came in: it goes back in the same one (`'field'` mode of the auto setting)."""
    return r.thinking_field or "reasoning_content"


def backfill(messages: list[dict[str, Any]]) -> None:
    """`openai_chat_send_back_thinking_parts: 'auto'`: when the request's assistant messages carry exactly one
    thinking field, a tool-calling assistant message after the last user message without it gets it, empty."""
    fields = {f for m in messages if m["role"] == "assistant" for f in THINKING_FIELDS if f in m}
    if len(fields) != 1:
        return
    (f,) = fields
    last_user = max((i for i, m in enumerate(messages) if m["role"] == "user"), default=-1)
    for m in messages[last_user + 1:]:
        if m["role"] == "assistant" and m.get("tool_calls") and f not in m:
            m[f] = ""


@dataclass
class WireConfig:
    model: str
    effort: str = ""        # ChatOpenAI(reasoning_effort=…): sent as is ("" = none)


@dataclass
class Notes:
    """Pydantic AI's responses, by their position among the engine's assistant messages (the wire's assistant
    message is rendered from the response, as Pydantic AI does, and checked against the engine's entry)."""
    responses: list[pai.Message] = field(default_factory=list)
    offset: int = 0   # responses a checkpoint replaced: the engine's first assistant message is responses[offset]


class WireMismatch(Exception):
    """The engine's assistant entry and Pydantic AI's response disagree (a rebuild bug)."""


def _check(engine_msg: dict[str, Any], r: pai.Message) -> None:
    text = "\n\n".join(p.content for p in r.parts if p.kind == "text")
    calls = [(p.call_id, p.tool_name) for p in r.parts if p.kind == "tool-call"]
    if engine_msg.get("text", "") != text or [(c.get("call_id"), c["tool"]) for c in engine_msg.get("tool_calls") or []] != calls:
        raise WireMismatch("an assistant message differs from Pydantic AI's response")


def conversation(request: dict[str, Any], notes: Notes) -> list[dict[str, Any]]:
    """The engine's messages as Chat Completions messages: context and conversation system messages, user messages
    (a message with parts sends them as content parts), assistant messages from Pydantic AI's responses, tool
    messages."""
    out: list[dict[str, Any]] = []
    k = notes.offset
    for m in request["messages"]:
        role = m["role"]
        if role in ("system", "user", "developer"):
            if m.get("parts") and role == "user":
                out.append({"role": "user", "content": [{"text": t, "type": "text"} for t in m["parts"]]})
            else:
                out.append({"role": role, "content": m["text"]})
        elif role == "assistant":
            if k >= len(notes.responses):
                raise WireMismatch(f"no response kept for assistant message {k + 1}")
            r = notes.responses[k]
            _check(m, r)
            a = assistant(r)
            if a is not None:
                out.append(a)
            k += 1
        else:
            out.append({"role": "tool", "tool_call_id": m["call_id"], "content": m["text"]})
    return out


def body(messages: list[dict[str, Any]], cfg: WireConfig, *, tool_defs: list[dict[str, Any]] | None,
         tool_choice: str | None = None, max_tokens: int | None = None, effort: str | None = None) -> dict[str, Any]:
    """OpenAIChatModel._completions_create's body, in the SDK's member order."""
    b: dict[str, Any] = {"model": cfg.model, "stream": False, "messages": messages}
    if max_tokens is not None:
        b["max_completion_tokens"] = max_tokens
    eff = cfg.effort if effort is None else effort
    if eff:
        b["reasoning_effort"] = eff
    if tool_defs:
        b["tool_choice"] = tool_choice or "auto"
        b["tools"] = tool_defs
    return b


def tool_defs(request_tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tool definitions (no `strict`: the compatible profile has no strict tool definitions)."""
    return chat.tools(request_tools)


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes, *, deliver_only: bool = False) -> dict[str, Any]:
    """An agent request. `deliver_only`: BrowserLoop's delivery-only turn, which the engine can't ask for from a
    pre_request hook (NOTES.md gap 4): the delivery tools only, `tool_choice: required` (delivery_tool_choice for a
    profile without `allowed_tools`). A text repair's turn asks for the same through the retry's `request`."""
    messages = [{"role": "system", "content": request["system"]}, *conversation(request, notes)]
    backfill(messages)
    params = request.get("params") or {}
    offered = request["tools"]
    choice = params.get("tool_choice")
    if deliver_only:
        offered = [t for name in tools.DELIVERY_TOOLS for t in request["tools"] if t["name"] == name]
        choice = "required"
    return body(messages, cfg, tool_defs=tool_defs(offered), tool_choice=choice,
                effort=params.get("reasoning_effort"))
