"""PR-Agent 0.51.0's wire: what LiteLLM 1.110.1 sends for `openai/<model>` with `[openai] api_base` (the OpenAI SDK
3.66.0's AsyncOpenAI, not streamed), and PR-Agent's same-model retries (research/pr-agent-versions/request-assembly.md).

The body, in LiteLLM's order: model (the `openai/` prefix dropped), messages (system, user), temperature
(config.temperature 0.2; LiteLLM's metadata says the model takes it), reasoning_effort (config.reasoning_effort,
sent because the model is in additional_reasoning_effort_models); compact JSON with raw UTF-8. Nothing else: no
max_tokens (max_output_tokens 0), no seed (-1), no user field, no stream.

Retries (LiteLLMAIHandler._chat_completion_with_retry, tenacity): a rejected request (429, a 5xx answer, a broken
connection) is sent again up to config.num_retries (4) times; any other API error (an empty answer, a 200 without
choices, a timeout, a 404) once more (MODEL_RETRIES 2 attempts); 400, 401, 403, 422 and an empty answer cut at the
length limit never. The waits (Retry-After or random exponential up to 20 s) are the host's.

Ported from PR-Agent 0.51.0 (MIT License, Copyright (c) 2026 The PR Agent).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

NUM_RETRIES = 4
MODEL_RETRIES = 2
AI_TIMEOUT = 120
NEVER = (400, 401, 403, 422)


@dataclass
class WireConfig:
    model: str
    temperature: float = 0.2
    reasoning_effort: str = "high"


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    msgs = [{"role": "system", "content": request["system"]}] if request["system"] else []
    for m in request["messages"]:
        if m["role"] != "user" or m.get("parts"):
            raise ValueError(f"PR-Agent sends a system and a user message, not {m.get('role')!r}")
        msgs.append({"role": "user", "content": m["text"]})
    return {"model": cfg.model, "messages": msgs, "temperature": cfg.temperature,
            "reasoning_effort": cfg.reasoning_effort}


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"))


def outcome(e: dict[str, Any]) -> tuple[str, str]:
    """('ok' | 'rejected' | 'error' | 'never', why) for one recorded answer."""
    status = int(e.get("status") or 0)
    if status == 0 or e.get("error") or e.get("client_disconnected"):
        if float(e.get("latency_s") or 0) >= AI_TIMEOUT - 1:
            return "error", "timed out (APITimeoutError)"
        return "rejected", f"no answer ({e.get('error') or 'disconnected'})"
    if status == 429 or status >= 500:
        return "rejected", f"HTTP {status}"
    if status in NEVER:
        return "never", f"HTTP {status}"
    if status != 200:
        return "error", f"HTTP {status}"
    try:
        b = json.loads(e["resp_text"])
        ch = b["choices"]
    except (ValueError, KeyError, TypeError):
        return "rejected", "an answer that isn't a chat completion"
    if not ch:
        return "error", "no choices"
    content = (ch[0].get("message") or {}).get("content")
    if not content or (isinstance(content, str) and content.isspace()):
        if ch[0].get("finish_reason") == "length":
            return "never", "empty content cut at the length limit"
        return "error", f"empty content (finish_reason: {ch[0].get('finish_reason')})"
    return "ok", ""


def send(stream: Any, b: dict[str, Any], notes: list[str]) -> tuple[dict[str, Any], list[str]]:
    """The request, sent again as PR-Agent's retry does. Returns the last recorded answer and the abandoned ones."""
    text = dumps(b)
    attempts: list[str] = []
    n = 0
    while True:
        n += 1
        e, _ = stream.send(b, text)
        kind, why = outcome(e)
        if kind == "ok":
            return e, attempts
        again = (kind == "rejected" and n <= NUM_RETRIES) or (kind == "error" and n < MODEL_RETRIES)
        notes.append(f"  seq {e.get('seq')}: {why}: " + ("PR-Agent sends the same request again" if again
                                                        else "PR-Agent gives up (the command fails)"))
        if not again:
            e = {**e, "_failed": why}
            return e, attempts
        attempts.append(f"seq {e.get('seq')}: {why}")


def failed(e: dict[str, Any]) -> bool:
    return "_failed" in e


def status_text(e: dict[str, Any]) -> str:
    return e.get("_failed", "")


def content(e: dict[str, Any]) -> str:
    if failed(e):
        return ""
    return json.loads(e["resp_text"])["choices"][0]["message"]["content"]
