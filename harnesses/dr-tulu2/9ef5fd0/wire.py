"""DR Tulu 2's wire through Verifiers' Chat Completions eval client (the run's client: runs/2026-12-10-dr-tulu2-rec1/
drtulu_run.py): verifiers 0.2.2.dev49 `OpenAIChatCompletionsClient` (verifiers/clients/openai_chat_completions_client.py)
posting with the OpenAI SDK 2.54.0 (`client.post("/chat/completions", body=…)`, not streaming; research/dr-tulu2-
versions/request-assembly.md).

The body, in this order: `model`; `messages`; prime-rl's eval sampling as configs/browsecomp-plus.json gives it
(`EvalSamplingConfig.to_sampling_args`: temperature, top_p, max_completion_tokens, then extra_body merged into the body:
presence_penalty, repetition_penalty, top_k, min_p); `tools`. The SDK writes it compactly with non-ASCII kept.
Messages as `to_native_prompt` writes Verifiers' messages: `{role, content}` for system and user;
`{role: "assistant", content, tool_calls, reasoning_content}` (content null when the reply had no text, tool_calls null
when none, each call `{type: "function", id, function: {name, arguments}}` with the model's own argument text);
`{role: "tool", tool_call_id, content}`. Tools: `{type: "function", function: {name, description, parameters,
strict: true}}`, the parameters as Verifiers' `convert_func_to_tool_def` writes them (with `additionalProperties:
false`, which the file's input schema carries).

The answer: `ChatCompletion.model_validate_json`, then `from_native_response`: content kept only when it has text (else
the refusal, else none); reasoning from `reasoning`, `reasoning_content`, `reasoning_details` (a string) in that
order, else "" when reasoning_details holds a text, summary, data or signature, else none; calls with string id, name
and arguments; content "" when there is nothing at all but reasoning tokens in the usage.

Ported from DR Tulu 2 (Apache-2.0, Copyright 2026 Allen Institute for AI) and Verifiers (Apache-2.0, Prime Intellect).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fausth.values import canonical, parse_json

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib.chat import dumps  # noqa: E402,F401  (compact JSON, non-ASCII kept: the SDK's body)

# configs/browsecomp-plus.json's sampling as EvalSamplingConfig.to_sampling_args orders it, extra_body after.
SAMPLING = {"temperature": 1.0, "top_p": 0.95, "max_completion_tokens": 32768,
            "presence_penalty": 1.5, "repetition_penalty": 1.0, "top_k": 20, "min_p": 0.0}


def body(request: dict[str, Any], model: str, sampling: dict[str, Any], extras: dict[int, dict[str, Any]]) -> dict:
    """The request body. `extras[i]` holds the i-th reply's wire fields the engine doesn't keep (content null or a
    string, reasoning_content null, "" or a string), by the reply's position in the conversation."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    k = 0
    for m in request["messages"]:
        if m["role"] == "user":
            messages.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            x = extras.get(k, {})
            k += 1
            calls = [{"type": "function", "id": c["call_id"],
                      "function": {"name": c["tool"], "arguments": c.get("args_text", canonical(c["args"]))}}
                     for c in m.get("tool_calls") or []]
            messages.append({"role": "assistant", "content": x.get("content", m.get("text") or None),
                             "tool_calls": calls or None,
                             "reasoning_content": x.get("reasoning_content", m.get("reasoning"))})
        elif m["role"] == "tool":
            messages.append({"role": "tool", "tool_call_id": m["call_id"], "content": m["text"]})
        else:
            raise ValueError(f"DR Tulu 2 sends no {m['role']!r} message")
    b: dict[str, Any] = {"model": model, "messages": messages}
    params = dict(sampling)
    if "max_tokens" in (request.get("params") or {}):
        params["max_completion_tokens"] = request["params"]["max_tokens"]
    b.update(params)
    if request.get("tools"):
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"], "strict": True}}
                      for t in request["tools"]]
    return b


class AnswerError(Exception):
    """What makes the client raise (a ModelError for Verifiers: the rollout ends with an error)."""


@dataclass
class Reply:
    content: str | None
    reasoning: str | None
    calls: list[dict[str, Any]] = field(default_factory=list)   # {id, name, arguments}
    finish: str | None = None
    completion_tokens: int = 0
    usage_seen: bool = False


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [p.get("text") for p in content if isinstance(p, dict) and p.get("type") == "text"]
        return " ".join(t for t in parts if isinstance(t, str)).strip()
    return ""


def _reasoning(msg: dict[str, Any]) -> str | None:
    for k in ("reasoning", "reasoning_content", "reasoning_details"):
        v = msg.get(k)
        if isinstance(v, str) and v:
            return v
    details = msg.get("reasoning_details")
    if isinstance(details, list) and any(isinstance(d, dict) and any(d.get(f) for f in (
            "text", "summary", "data", "signature", "encrypted_content")) for d in details):
        return ""
    return None


def parse(text: str) -> Reply:
    """A recorded answer (status 200) as the client reads it; AnswerError where it raises."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise AnswerError(f"the answer isn't JSON: {e}") from None
    if not isinstance(data, dict) or not isinstance(data.get("choices"), list):
        raise AnswerError("the answer is no chat completion (no choices): ChatCompletion.model_validate_json raises")
    if len(data["choices"]) != 1:
        raise AnswerError(f"{len(data['choices'])} choices, expected 1")
    choice = data["choices"][0]
    msg = choice.get("message") or {}
    usage = data.get("usage") or {}
    reasoning_tokens = ((usage.get("completion_tokens_details") or {}).get("reasoning_tokens"))
    reasoning_tokens = reasoning_tokens if isinstance(reasoning_tokens, int) else 0
    content = msg.get("content") if _text(msg.get("content")) else None
    if content is None and isinstance(msg.get("refusal"), str) and msg["refusal"]:
        content = msg["refusal"]
    calls = []
    for c in msg.get("tool_calls") or []:
        fn = c.get("function") or {}
        if isinstance(c.get("id"), str) and isinstance(fn.get("name"), str) and isinstance(fn.get("arguments"), str):
            calls.append({"id": c["id"], "name": fn["name"], "arguments": fn["arguments"]})
    reasoning = _reasoning(msg)
    if not (content or calls or reasoning is not None or reasoning_tokens > 0):
        raise AnswerError("Model returned no content and did not call any tools")
    if content is None and reasoning is None and not calls and reasoning_tokens > 0:
        content = ""
    ct = usage.get("completion_tokens") if isinstance(usage.get("completion_tokens"), int) else None
    return Reply(content, reasoning, calls, choice.get("finish_reason"), ct or 0,
                 usage_seen=isinstance(usage.get("prompt_tokens"), int) and ct is not None)


def to_fausth(r: Reply) -> dict[str, Any]:
    """The engine's response: the text, the calls with the model's argument text as `raw` (`as_sent`), reasoning."""
    out: dict[str, Any] = {"text": r.content if isinstance(r.content, str) else ""}
    if r.reasoning:
        out["reasoning"] = r.reasoning
    calls = []
    for c in r.calls:
        call: dict[str, Any] = {"tool": c["name"], "call_id": c["id"]}
        try:
            call["args"], call["raw"] = parse_json(c["arguments"]), c["arguments"]
        except ValueError as e:
            call["malformed"], call["parse_error"] = c["arguments"], str(e)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if r.finish:
        out["finish"] = r.finish
    return out


def extras(r: Reply) -> dict[str, Any]:
    """The reply's wire fields as DR Tulu 2 sends them back (content None vs text, reasoning_content None/""/text)."""
    return {"content": r.content, "reasoning_content": r.reasoning}
