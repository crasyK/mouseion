"""STORM 1.1.1's wire: what its LitellmModel sends through LiteLLM 1.77.5 for `openai/<model>` with `api_base` (the
OpenAI SDK 1.109.1's sync client, not streamed), and the SDK's own resends (research/storm-versions/request-assembly.md).

The body, in the SDK's order: messages (one user message, the dspy prompt), model (the `openai/` prefix dropped),
max_tokens (the role's; dspy's extension request: min(max(75, mt // 2), mt)), then the request's own parameters
(harness.yaml's `request`: temperature 1.0, top_p 0.9; an extension's `retry` adds n 1 and temperature 0.0), in the
order n, temperature, top_p; compact JSON with raw UTF-8 (httpx 0.28's `json=`). STORM sends no
reasoning setting, no seed, no stream.

Resends (openai._base_client): a 408, 409, 429 or 5xx answer, or no answer (a broken connection, the read timeout of
600 s), is sent again up to max_retries 2 times (LiteLLM passes no num_retries), the same body with
`x-stainless-retry-count: <n>`. The waits (0.5 s doubling, Retry-After) are the host's. Any other failure raises.

Ported from STORM 1.1.1 / LiteLLM / the OpenAI Python SDK (MIT, Apache-2.0).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

MAX_RETRIES = 2
TIMEOUT = 600.0
RESEND = (408, 409, 429)


@dataclass
class WireConfig:
    model: str
    max_tokens: int           # the role's (STORM's LitellmModel kwargs)


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    if request.get("system"):
        raise ValueError("STORM's dspy prompt is one user message, no system message")
    msgs = request["messages"]
    if len(msgs) != 1 or msgs[0]["role"] != "user" or msgs[0].get("parts"):
        raise ValueError("STORM sends one user message")
    params = request.get("params") or {}
    b: dict[str, Any] = {"messages": [{"role": "user", "content": msgs[0]["text"]}], "model": cfg.model,
                         "max_tokens": params.get("max_tokens", cfg.max_tokens)}
    for k in ("n", "temperature", "top_p"):
        if params.get(k) is not None:
            b[k] = params[k]
    return b


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"))


def outcome(e: dict[str, Any]) -> tuple[str, str]:
    """('ok' | 'resend' | 'error', why) for one recorded answer."""
    status = int(e.get("status") or 0)
    if status == 0 or e.get("error") or e.get("client_disconnected"):
        return "resend", f"no answer ({e.get('error') or 'disconnected'})"
    if status in RESEND or status >= 500:
        return "resend", f"HTTP {status}"
    if status != 200:
        return "error", f"HTTP {status}"
    try:
        b = json.loads(e["resp_text"])
        ch = b["choices"]
        ch[0]["message"]
    except (ValueError, KeyError, TypeError, IndexError):
        return "error", "an answer that isn't a chat completion"
    return "ok", ""


def content(e: dict[str, Any]) -> str | None:
    """The first choice's content as STORM reads it (`c.message.content`: None stays None)."""
    return json.loads(e["resp_text"])["choices"][0]["message"].get("content")


def reasoning(e: dict[str, Any]) -> str:
    m = json.loads(e["resp_text"])["choices"][0]["message"]
    r = m.get("reasoning")
    return r if isinstance(r, str) else ""
