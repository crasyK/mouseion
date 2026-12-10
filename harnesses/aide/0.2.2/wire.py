"""AIDE ML 0.2.2's wire: what backend_openai.query sends through the OpenAI SDK (2.7.1 in the release-date lock) on
the Chat Completions path (OPENAI_BASE_URL set and a model name that isn't gpt-*/o<digit>-*/codex-mini-latest), and
how it reads the answer (research/aide-versions/request-assembly.md).

The body: `chat.completions.create(messages=…, model=…, temperature=…[, tools=…, tool_choice=…])`, which the SDK
writes in its own parameter order (messages, model, temperature, tool_choice, tools) and httpx serialises with
`json.dumps(ensure_ascii=False, separators=(",", ":"))`. No stream, no max_tokens (AIDE passes None, dropped), no
reasoning effort. The messages are opt_messages_to_list(system, None): one system message.

Ported from AIDE ML 0.2.2 (MIT License, Copyright (c) 2024 Weco AI Ltd).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fausth.values import parse_json


@dataclass
class WireConfig:
    model: str
    temperature: float = 0.5   # agent.code.temp and agent.feedback.temp (config.yaml defaults, both 0.5)


def body(request: dict[str, Any], cfg: WireConfig, *, fallback: bool = False) -> dict[str, Any]:
    """The neutral request as AIDE's body. A request offering tools is the review: AIDE names its one function in
    tool_choice (gap 3: the file says `required`, the only form Fausth has besides auto/none). `fallback`: the same
    request sent again without tools and tool_choice, after a 400 whose text names "function calling" or "tools"."""
    messages = [{"role": "system", "content": request["system"]}] if request["system"] else []
    for m in request["messages"]:   # never: the hook `node` replaces the context with no messages
        raise ValueError(f"AIDE sends only a system message, not {m.get('role')!r}")
    b: dict[str, Any] = {"messages": messages, "model": cfg.model, "temperature": cfg.temperature}
    tools = request.get("tools") or []
    if tools and not fallback:
        if len(tools) != 1 or request.get("params", {}).get("tool_choice") != "required":
            raise ValueError("AIDE's review request offers exactly one function and names it in tool_choice")
        t = tools[0]
        b["tool_choice"] = {"type": "function", "function": {"name": t["name"]}}
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"]}}]
    return b


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- the answer

def status_error(status: int, text: str) -> str:
    """str() of the OpenAI SDK's APIStatusError for an answer (_make_status_error_from_response): AIDE looks for
    "function calling" or "tools" in it, lowercased, to fall back to a request without tools."""
    err_text = text.strip()
    try:
        b = json.loads(err_text)
        return f"Error code: {status} - {b}"
    except Exception:  # noqa: BLE001
        return err_text or f"Error code: {status}"


def retried(status: int | None) -> bool:
    """backoff_create's retry_exceptions: RateLimitError (429), APIConnectionError and APITimeoutError (no answer),
    InternalServerError (>= 500). The client itself has max_retries=0."""
    return status is None or status == 0 or status == 429 or status >= 500


def falls_back(status: int, text: str) -> bool:
    msg = status_error(status, text).lower()
    return status == 400 and ("function calling" in msg or "tools" in msg)


def message(text: str) -> dict[str, Any]:
    """choices[0].message of a 200 answer, as the SDK hands it on (raises where AIDE's process dies: no choices, no
    usage, which query reads for its token counts)."""
    b = json.loads(text)
    m = b["choices"][0]["message"]
    if not isinstance(b.get("usage"), dict):
        raise ValueError("the answer has no usage (backend_openai.query reads response.usage.prompt_tokens)")
    return m


def to_fausth(m: dict[str, Any]) -> dict[str, Any]:
    """The engine's response (spec §14): the text, the calls with the provider's ids and raw argument text. Every
    reply goes to the engine; the post_response hook `reply` decides what AIDE does with it."""
    out: dict[str, Any] = {"text": m.get("content") if isinstance(m.get("content"), str) else ""}
    if isinstance(m.get("reasoning_content"), str):
        out["reasoning"] = m["reasoning_content"]
    calls = []
    for tc in m.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw = fn.get("arguments")
        call: dict[str, Any] = {"tool": fn.get("name") if isinstance(fn.get("name"), str) else ""}
        try:
            call["args"], call["raw"] = parse_json(raw), raw
        except (ValueError, TypeError) as e:
            call["malformed"], call["parse_error"] = raw if isinstance(raw, str) else json.dumps(raw), str(e)
        if isinstance(tc.get("id"), str) and tc["id"]:
            call["call_id"] = tc["id"]
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    return out
