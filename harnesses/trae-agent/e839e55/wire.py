"""Trae Agent e839e55's Responses wire, as Harbor 0.27.0 runs it (`openai/<model>` → Trae's `openai` provider →
`client.responses.create`, not streamed): the request body the OpenAI Python SDK 1.86.0 and httpx 0.28.1 write from
Trae's history, built from the engine's neutral request, and Trae's reading of the answer.

Ported from Trae Agent (MIT, Copyright 2025 ByteDance Ltd. and/or its affiliates): trae_agent/utils/llm_clients/
openai_client.py (OpenAIClient.chat, parse_messages, parse_tool_call_result, _create_openai_response). Research:
research/trae-agent-versions/request-assembly.md §3 and §5.

The bytes: httpx writes `json=` bodies as `json.dumps(obj, ensure_ascii=False, separators=(",", ":"),
allow_nan=False)`; the SDK builds the top-level dict from its keyword arguments in its own order (1.86.0: `input`,
`model`, `max_output_tokens`, `temperature`, `tools`, `top_p`; NOT_GIVEN left out); everything inside comes from
Trae's dicts in insertion order.

What Trae's history holds that the engine's request doesn't (NOTES.md gaps 4 and 5): each `function_call` item as the
response gave it, with its `id` (`fc_…`) and `status` and the model's own spelling of the tool name (Trae normalises
names only to look the tool up). The host keeps each reply's items (`Notes`), and `body` checks that the engine's
assistant message agrees with the reply it was given.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

# The SDK's keyword order for responses.create (openai 1.86.0; 2.x and 3.x order them otherwise: research README).
TOP_KEYS = ("input", "model", "max_output_tokens", "temperature", "tools", "top_p")


def dumps(body: Any) -> str:
    """httpx 0.28's JSON writer."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def normalize_name(name: str) -> str:
    """ToolExecutor._normalize_name: lower-case, `_` removed."""
    return name.lower().replace("_", "")


# ---------------------------------------------------------------- the answer: OpenAIClient.chat's reading

class AnswerError(Exception):
    """An answer the SDK would not turn into a Response (not JSON, no `output` list)."""


@dataclass
class Reply:
    items: list[dict[str, Any]]      # the function_call items Trae appends to its history, in output order
    content: str                      # the text of the last `message` item's output_text parts ("" when none)
    reasoning: str | None             # reasoning_text of the reasoning items (logged; never sent back)
    status: str | None                # the Response's status (Trae's finish_reason)
    usage: dict[str, Any] | None
    model: str | None = None


def parse_response(text: str) -> Reply:
    try:
        obj = json.loads(text)
    except ValueError as e:
        raise AnswerError(f"not JSON: {e}") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("output"), list):
        raise AnswerError("no output list")
    items: list[dict[str, Any]] = []
    content = ""
    reasoning: list[str] = []
    for it in obj["output"]:
        t = it.get("type")
        if t == "function_call":
            item = {"arguments": it["arguments"], "call_id": it["call_id"], "name": it["name"],
                    "type": "function_call"}
            if it.get("status"):
                item["status"] = it["status"]
            if it.get("id"):
                item["id"] = it["id"]
            items.append(item)
        elif t == "message":
            # each message item replaces the text of the one before (openai_client.py: `content = "".join(...)`)
            content = "".join(p.get("text", "") for p in it.get("content") or [] if p.get("type") == "output_text")
        elif t == "reasoning":
            reasoning += [p.get("text", "") for p in it.get("content") or [] if p.get("type") == "reasoning_text"]
    return Reply(items, content, "".join(reasoning) if reasoning else None, obj.get("status"), obj.get("usage"),
                 obj.get("model"))


def loads_args(text: str) -> tuple[bool, Any]:
    """Trae's `json.loads(output_block.arguments) if output_block.arguments else {}`: (parsed, value)."""
    if not text:
        return True, {}
    try:
        return True, json.loads(text)
    except ValueError:
        return False, None


def to_fausth(reply: Reply, recorded: dict[str, str] | None = None) -> dict[str, Any]:
    """The engine's response (spec §14): the text, the reasoning, the calls with the provider's ids and the argument
    text as received (`as_sent`), the usage, the Response's status as `finish`. A text Python's json.loads rejects is
    `malformed` (the reply hook ends the run on it); a valid JSON text that isn't an object is `malformed` too, with
    the text Trae's tool answered as `parse_error` (`recorded` maps call ids to it). An empty text is `{}` without
    `raw` (Trae reads it as {}; NOTES.md gap 6)."""
    out: dict[str, Any] = {"text": reply.content}
    if reply.reasoning is not None:
        out["reasoning"] = reply.reasoning
    calls = []
    for it in reply.items:
        call: dict[str, Any] = {"tool": it["name"], "call_id": it["call_id"]}
        ok, args = loads_args(it["arguments"])
        if ok and isinstance(args, dict) and _finite(args):
            call["args"] = args
            if it["arguments"]:
                call["raw"] = it["arguments"]
        else:
            call["malformed"] = it["arguments"]
            call["parse_error"] = (recorded or {}).get(it["call_id"], "") if ok else ""
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.usage is not None:
        out["usage"] = reply.usage
    if reply.status is not None:
        out["finish"] = reply.status
    return out


def _finite(v: Any) -> bool:
    """Python's json.loads also reads NaN and Infinity, which a Fausth value can't hold (NOTES.md gap 6)."""
    if isinstance(v, float):
        return v == v and v not in (float("inf"), float("-inf"))
    if isinstance(v, dict):
        return all(_finite(x) for x in v.values())
    if isinstance(v, list):
        return all(_finite(x) for x in v)
    return True


def unparseable(reply: Reply) -> list[str]:
    """The call ids whose argument text json.loads rejects (Trae's step raises on the first)."""
    return [it["call_id"] for it in reply.items if not loads_args(it["arguments"])[0]]


# ---------------------------------------------------------------- the request body

@dataclass
class WireConfig:
    model: str                      # the config's `model` (the request's `model`)
    max_tokens: int = 16384         # Harbor's max_tokens → max_output_tokens
    temperature: float = 0.7
    top_p: float = 0.95


@dataclass
class Notes:
    """Per assistant message of the conversation the engine renders, in order: the reply it came from."""
    replies: list[Reply] = field(default_factory=list)


class WireMismatch(Exception):
    """The engine's assistant entry and the reply Trae keeps disagree (a rebuild bug)."""


def _args_text(call: dict[str, Any]) -> str:
    return call["args_text"] if "args_text" in call else json.dumps(call["args"], ensure_ascii=False,
                                                                    separators=(",", ":"))


def history_items(m: dict[str, Any], reply: Reply, k: int) -> list[dict[str, Any]]:
    """What OpenAIClient.chat appended for a reply: its function_call items as received, then its text as an
    assistant `message` item when the text isn't empty."""
    calls = m.get("tool_calls") or []
    if [c["call_id"] for c in calls] != [it["call_id"] for it in reply.items]:
        raise WireMismatch(f"assistant message {k}: the engine's calls differ from the reply's")
    if (m.get("text") or "") != reply.content:
        raise WireMismatch(f"assistant message {k}: the engine's text differs from the reply's")
    out: list[dict[str, Any]] = []
    for c, it in zip(calls, reply.items):
        if normalize_name(c["tool"]) != normalize_name(it["name"]):
            raise WireMismatch(f"assistant message {k}: call {it['call_id']} runs as {c['tool']}, not {it['name']}")
        # The engine carries the text as sent (`as_sent`) for a call it read; an empty or non-object text it shows as
        # `{}`, which Trae doesn't: the item's own text goes back (NOTES.md gap 6).
        ok, args = loads_args(it["arguments"])
        if ok and it["arguments"] and isinstance(args, dict) and _finite(args) and _args_text(c) != it["arguments"]:
            raise WireMismatch(f"assistant message {k}: call {it['call_id']}'s argument text differs from the reply's")
        out.append(dict(it))
    if reply.content != "":
        out.append({"content": reply.content, "role": "assistant", "type": "message"})
    return out


def body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    """OpenAIClient._create_openai_response with the history the client keeps: `system` and `user` items as
    {"role","content"}, each reply's items (history_items), each result as {"type":"function_call_output",
    "call_id","output"}; the four tools as FunctionToolParam(name, description, parameters, strict=True,
    type="function"). No stream, store, reasoning, instructions, tool_choice or parallel_tool_calls."""
    items: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    k = 0
    for m in request["messages"]:
        if m["role"] == "user":
            items.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            if k >= len(notes.replies):
                raise WireMismatch(f"no reply kept for assistant message {k + 1}")
            items += history_items(m, notes.replies[k], k + 1)
            k += 1
        elif m["role"] == "tool":
            items.append({"type": "function_call_output", "call_id": m["call_id"], "output": m["text"]})
        else:
            raise WireMismatch(f"a {m['role']} message (Trae has no context messages)")
    tools = [{"name": t["name"], "description": t["description"], "parameters": t["input"], "strict": True,
              "type": "function"} for t in request["tools"]]
    kw: dict[str, Any] = {"input": items, "model": cfg.model, "max_output_tokens": cfg.max_tokens}
    if not any(x in cfg.model for x in ("o3", "o4-mini", "gpt-5")):
        kw["temperature"] = cfg.temperature
    if tools:
        kw["tools"] = tools
    kw["top_p"] = cfg.top_p
    return {k2: kw[k2] for k2 in TOP_KEYS if k2 in kw}
