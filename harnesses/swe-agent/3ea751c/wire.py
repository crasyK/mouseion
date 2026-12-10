"""SWE-agent main 3ea751c's wire, as Harbor 0.27.0 runs it: LiteLLM 1.111.0 (`openai/` provider, `api_base`) through
the OpenAI SDK 3.59.0 (httpx2), one unstreamed Chat Completions request per model call
(research/swe-agent-versions/request-assembly.md).

Ported from SWE-agent (MIT License, Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao,
Karthik Narasimhan, Ofir Press) and LiteLLM (MIT, Copyright (c) 2023 Berri AI); the reply handling is mini-swe-agent
2.4.6's rebuild's (harnesses/mini-swe-agent/2.4.6/wire.py), the same LiteLLM path.

What SWE-agent's history is (agents.py, models.py `_history_to_messages`, history_processors.py):
- the system message, a string;
- the instance message and every tool result as **one-part lists** `[{"type":"text","text":…}]`: the cache_control
  history processor marks the last two user/tool messages before each request and, since it changes the stored
  history in place, leaves every message it ever marked a list; the two newest carry `cache_control` (inside the
  part for a user message, on the message itself for a tool message);
- each accepted reply rebuilt as `{"role":"assistant","content":<content or "">,"tool_calls":[<LiteLLM's to_dict()
  of the one call>]}`: no reasoning, the provider's call extras first, the model's argument text byte for byte;
- during a re-ask only, after the kept history: the failed reply's text as `{"role":"assistant","content":…}` and
  the error as `{"role":"user","content":…}`, both strings and unmarked.
The engine's request has the same messages (the re-ask's two are the post_response hook's `replace_context`
messages); `main_body` writes them in these shapes and checks each kept assistant message against the reply it
came from.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from fausth.values import canonical, parse_json

MESSAGE_FIELDS = frozenset({"content", "role", "refusal", "tool_calls", "function_call", "audio", "images",
                            "reasoning_content", "thinking_blocks", "reasoning_items", "provider_specific_fields",
                            "annotations"})
_THINK = re.compile(r"<(?:think|thinking|budget:thinking)>(.*?)</(?:think|thinking|budget:thinking)>(.*)", re.S)
EPHEMERAL = {"type": "ephemeral"}


def dumps(body: Any) -> str:
    """How the OpenAI SDK 3.59.0 writes the body: compact, UTF-8 (no ASCII escapes), keys as given."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- the reply as LiteLLM parses it

def _reasoning_and_content(m: dict[str, Any]) -> tuple[Any, Any]:
    """litellm reasoning_utils: `reasoning_content`, else `reasoning`, else a leading <think>…</think> block, which
    is then cut out of the content."""
    content = m.get("content")
    if "reasoning_content" in m:
        return m["reasoning_content"], content
    if "reasoning" in m:
        return m["reasoning"], content
    if isinstance(content, str) and content:
        hit = _THINK.match(content)
        if hit:
            return hit.group(1), hit.group(2)
    return None, content


def tool_call_dict(tc: dict[str, Any]) -> dict[str, Any]:
    """ChatCompletionMessageToolCall(**tc).to_dict(): the provider's extra keys first (`index`, …), then function
    {arguments, name}, id, and type `function` when the provider gave none."""
    out = {k: v for k, v in tc.items() if k not in ("function", "id", "type")}
    fn = tc.get("function") or {}
    out["function"] = {"arguments": fn.get("arguments"), "name": fn.get("name")}
    out["id"] = tc.get("id")
    out["type"] = tc.get("type") or "function"
    return out


@dataclass
class Reply:
    message: dict[str, Any]          # choices[0].message as the provider sent it
    content: str                     # LiteLLM's message.content or "" (SWE-agent's step.output)
    reasoning: str | None
    tool_calls: list[dict[str, Any]]  # LiteLLM's calls as to_dict() gives them
    finish_reason: str
    usage: dict[str, Any] | None


def parse_reply(text: str) -> Reply:
    """An unstreamed Chat Completions answer, as LiteLLM's convert_to_model_response_object reads it."""
    body = json.loads(text)
    choice = body["choices"][0]
    m = choice["message"]
    reasoning, content = _reasoning_and_content(m)
    finish = choice.get("finish_reason") or choice.get("finish_details") or "stop"
    if finish == "stop" and m.get("tool_calls"):
        finish = "tool_calls"
    calls = [tool_call_dict(tc) for tc in (m.get("tool_calls") or [])]
    usage = body.get("usage") if isinstance(body.get("usage"), dict) else None
    return Reply(m, content or "", reasoning if isinstance(reasoning, str) else None, calls, finish, usage)


def py312_json_error(text: str) -> str | None:
    """CPython 3.12's json.loads message for `text`, or None when it parses (only for the engine's `malformed`)."""
    try:
        json.loads(text)
        return None
    except json.JSONDecodeError as e:
        return f"{e.msg}: line {e.lineno} column {e.colno} (char {e.pos})"
    except (TypeError, RecursionError) as e:
        return str(e)


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response (spec §14): LiteLLM's text and reasoning, the calls with the provider's ids and raw
    argument text (`as_sent` sends it back as it is), LiteLLM's finish reason. Every reply goes to the engine; the
    post_response hook `reask` decides which ones SWE-agent runs."""
    out: dict[str, Any] = {"text": reply.content}
    if reply.reasoning is not None:
        out["reasoning"] = reply.reasoning
    calls = []
    for tc in reply.tool_calls:
        fn = tc["function"]
        raw, name = fn.get("arguments"), fn.get("name")
        call: dict[str, Any] = {"tool": name if isinstance(name, str) else ""}
        error = py312_json_error(raw) if isinstance(raw, str) else "not text"
        if error is None:
            try:
                call["args"], call["raw"] = parse_json(raw), raw
            except ValueError as e:  # JSON CPython reads but Fausth can't hold (NaN, Infinity)
                call["malformed"], call["parse_error"] = raw, str(e)
        else:
            call["malformed"] = raw if isinstance(raw, str) else json.dumps(raw)
            call["parse_error"] = error
        if isinstance(tc.get("id"), str) and tc["id"]:
            call["call_id"] = tc["id"]
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.usage is not None:
        out["usage"] = reply.usage
    out["finish"] = reply.finish_reason
    return out


# ---------------------------------------------------------------- the request body

@dataclass
class WireConfig:
    model: str              # `openai/<id>` minus the provider prefix
    effort: str = ""        # completion_kwargs.reasoning_effort ("" = none)
    temperature: float = 1.0  # Harbor's patch with an effort on an `openai/` model; top_p null


@dataclass
class Notes:
    """What SWE-agent's history holds that the engine's request doesn't: each accepted reply (its content and its one
    call as LiteLLM's to_dict() gives it), by its position among the kept assistant messages."""
    accepted: list[Reply] = field(default_factory=list)


class WireMismatch(Exception):
    """The engine's request and SWE-agent's history disagree (a rebuild bug)."""


def is_transient(i: int, m: dict[str, Any]) -> bool:
    """A re-ask's message: an assistant message without calls (every kept one has exactly one), or a user message
    after the first (the instance message is the only kept one)."""
    return (m["role"] == "assistant" and not m.get("tool_calls")) or (m["role"] == "user" and i > 0)


def _args_text(call: dict[str, Any]) -> str:
    return call["args_text"] if "args_text" in call else canonical(call["args"])


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    """litellm.completion(model, messages, temperature, top_p=None, …, reasoning_effort, api_base, tools) →
    {"model","messages","temperature","tools","reasoning_effort"} (litellm 1.111.0's order)."""
    conv = request["messages"]
    kept_ut = [i for i, m in enumerate(conv) if not is_transient(i, m) and m["role"] in ("user", "tool")]
    marked = set(kept_ut[-2:])  # CacheControlHistoryProcessor(last_n_messages=2) on the kept history
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    k = 0  # kept assistant messages so far
    last_call_id = None
    for i, m in enumerate(conv):
        if is_transient(i, m):
            messages.append({"role": m["role"], "content": m["text"]})
        elif m["role"] == "user":
            part: dict[str, Any] = {"type": "text", "text": m["text"]}
            if i in marked:
                part["cache_control"] = dict(EPHEMERAL)
            messages.append({"role": "user", "content": [part]})
        elif m["role"] == "assistant":
            if k >= len(notes.accepted):
                raise WireMismatch(f"no accepted reply for kept assistant message {k + 1}")
            rep = notes.accepted[k]
            calls = m.get("tool_calls") or []
            if m.get("text", "") != rep.content:
                raise WireMismatch(f"assistant message {k + 1}: text differs from the reply's content")
            if len(calls) != 1 or len(rep.tool_calls) != 1 or calls[0]["tool"] != rep.tool_calls[0]["function"]["name"]:
                raise WireMismatch(f"assistant message {k + 1}: calls differ from the reply's")
            tc = rep.tool_calls[0]
            if _args_text(calls[0]) != tc["function"]["arguments"]:
                raise WireMismatch(f"assistant message {k + 1}: argument text differs from the model's (as_sent)")
            messages.append({"role": "assistant", "content": rep.content, "tool_calls": [tc]})
            last_call_id = tc["id"]
            k += 1
        else:  # tool
            msg: dict[str, Any] = {"role": "tool", "content": [{"type": "text", "text": m["text"]}],
                                   "tool_call_id": last_call_id}
            if i in marked:
                msg["cache_control"] = dict(EPHEMERAL)
            messages.append(msg)
    body: dict[str, Any] = {"model": cfg.model, "messages": messages, "temperature": cfg.temperature}
    if request["tools"]:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["input"]}} for t in request["tools"]]
    if cfg.effort:
        body["reasoning_effort"] = cfg.effort
    return body
