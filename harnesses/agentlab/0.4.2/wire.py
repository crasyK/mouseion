"""AgentLab 0.4.2's wire with its self-hosted "vllm" backend (agentlab/llm/chat_api.py VLLMChatModel → ChatModel):
an OpenAI client (openai 1.109.1, httpx 0.29.0) with base URL VLLM_API_URL and key VLLM_API_KEY, one unstreamed
`POST <base_url>/chat/completions` per request (research/agentlab-versions/request-assembly.md).

The body, as ChatModel.__call__ asks for it and the SDK writes it: `create(model, messages, n=1, temperature,
max_completion_tokens, logprobs=False)` in the SDK's parameter order (messages, model, logprobs,
max_completion_tokens, n, temperature), compact JSON with non-ASCII as is (httpx's json=). `messages` is the
Discussion as AgentLab built it, never merged: the system message, the step's user message as a list of five text
parts ({"type": "text", "text": …}), and on a parse retry each reply as {"role": "assistant", "content": <text>,
"log_probs": null} (AIMessage keeps a log_probs member, sent as is) followed by the ParseError's text as a plain user
message. Nothing of the reply but its text goes back: no reasoning, whatever the provider sent.

Retries: the SDK sends a request again itself on no answer, 408, 409, 429 and 5xx (max_retries 2, its own back-off,
`x-stainless-retry-count` 1 and 2); any OpenAI error that comes through (also a 400, or a 200 without usage, which
ChatModel turns into an OpenRouterError) makes ChatModel wait 60 s and send the same request again, 4 times
(n_retry_server) before AgentLab's step raises. Headers are not compared by the replay (the proxy keeps them).

Ported from AgentLab 0.4.2 (Apache License 2.0, Copyright 2024 ServiceNow).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class WireConfig:
    model: str
    temperature: float = 0.1       # BaseModelArgs.temperature's default (SelfHostedModelArgs doesn't change it)
    max_tokens: int = 16_384       # SelfHostedModelArgs(max_new_tokens=…) as run_task.py sets it


def conversation(request: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in request["messages"]:
        role = m["role"]
        if role == "user":
            if m.get("parts"):
                out.append({"role": "user", "content": [{"type": "text", "text": t} for t in m["parts"]]})
            else:
                out.append({"role": "user", "content": m["text"]})
        elif role == "assistant":
            out.append({"role": "assistant", "content": m.get("text"), "log_probs": None})
        else:
            raise ValueError(f"GenericAgent sends no {role!r} message")
    return out


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    messages = [{"role": "system", "content": request["system"]}, *conversation(request)]
    return {"messages": messages, "model": cfg.model, "logprobs": False, "max_completion_tokens": cfg.max_tokens,
            "n": 1, "temperature": cfg.temperature}


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def answered(status: int | None, text: str | None) -> bool:
    """A whole answer AgentLab reads: 200 with a choice and usage (anything else is sent again)."""
    if status != 200 or not text:
        return False
    try:
        b = json.loads(text)
    except ValueError:
        return False
    return isinstance(b, dict) and isinstance(b.get("usage"), dict) and bool(b.get("choices"))


def message(text: str) -> dict[str, Any]:
    return json.loads(text)["choices"][0]["message"]


def to_fausth(m: dict[str, Any]) -> dict[str, Any]:
    """The engine's response: the text (AIMessage(content)); the reasoning is logged, never sent back."""
    out: dict[str, Any] = {"text": m["content"] if isinstance(m.get("content"), str) else ""}
    for f in ("reasoning", "reasoning_content"):
        if isinstance(m.get(f), str) and m[f]:
            out["reasoning"] = m[f]
            break
    return out
