"""DeerFlow 2.2.0's wire: what its model, PatchedChatDeepSeek (deerflow/models/patched_deepseek.py over langchain-deepseek's
ChatDeepSeek over langchain-openai's BaseChatOpenAI), sends to `$OPENAI_BASE_URL/chat/completions` and how it reads
the streamed answer (research/deerflow-versions/request-assembly.md).

The body, as BaseChatOpenAI._get_request_payload builds it and the OpenAI SDK writes it (compact JSON, non-ASCII
kept): `messages`, `model`, then the model's parameters in the order the payload has them: `max_tokens`,
`reasoning_effort`, `stream: true`, `temperature`, `tools` (only with tools), `top_p`, then `extra_body` merged:
`tool_stream: true` (config.example.yaml's GLM profile) and `thinking: {type: enabled, clear_thinking: true}`
(DeerFlow's reasoning contract, dialect openai_extra_body, history clear).

Messages (_convert_message_to_dict, then PatchedChatDeepSeek's restore): `{content, role}` for the system prompt and a
user message, `name` between them for the user's own message (ThreadDataMiddleware names it "user-input"; the
durable-context and summary messages have none); an assistant message `{content, role, tool_calls, reasoning_content}`
(content "" rather than null beside calls, each call `{type: "function", id, function: {name, arguments}}` with the
arguments `json.dumps(args, ensure_ascii=False)` (the engine's `python_dumps` form), `reasoning_content` the reply's
reasoning, or "" when it had none: thinking-mode tool turns need it); a tool message `{content, role, tool_call_id}`
(its name dropped). An assistant message without calls carries no `tool_calls` and its reasoning only when it had
some.

The answer: server-sent chunks merged as LangChain merges AIMessageChunks (merge_dicts): content joined, reasoning
from `reasoning_content` when a delta has it, else OpenRouter's `reasoning` (ChatDeepSeek's chunk conversion), calls
by index (`id` kept when repeated, `name` and `arguments` joined), the arguments read by json.loads(strict=False)
(an empty text is `{}`), usage from the usage chunk (`total_tokens`, which the summarization trigger reads), and
`model_provider` "deepseek" on every chunk with choices (ChatDeepSeek's), "openai" on one without (BaseChatOpenAI's),
joined as merge_dicts joins strings that differ.

Ported from DeerFlow (MIT License, Copyright (c) 2025 Bytedance Ltd. and/or its affiliates) and LangChain (MIT
License, Copyright (c) LangChain, Inc.).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import sse  # noqa: E402

EXTRA_BODY = {"tool_stream": True, "thinking": {"type": "enabled", "clear_thinking": True}}


def body(request: dict[str, Any], model: str, *, user_input: str | None) -> dict[str, Any]:
    """The neutral request (spec §9) as DeerFlow's body. `user_input`: the user's own message as the requests show it
    (framed), which carries `name: "user-input"`."""
    msgs: list[dict[str, Any]] = []
    if request.get("system"):
        msgs.append({"content": request["system"], "role": "system"})
    for m in request["messages"]:
        role = m["role"]
        if role == "user":
            if "parts" in m:
                raise ValueError("DeerFlow sends no user message with parts")
            out: dict[str, Any] = {"content": m["text"]}
            if user_input is not None and m["text"] == user_input:
                out["name"] = "user-input"
            out["role"] = "user"
            msgs.append(out)
        elif role == "assistant":
            tcs = m.get("tool_calls") or []
            out = {"content": m.get("text", ""), "role": "assistant"}
            if tcs:
                out["tool_calls"] = [{"type": "function", "id": c["call_id"],
                                      "function": {"name": c["tool"],
                                                   "arguments": c["args_text"] if "args_text" in c
                                                   else json.dumps(c["args"], ensure_ascii=False)}}
                                     for c in tcs]
                out["content"] = out["content"] or ""
            if m.get("reasoning"):
                out["reasoning_content"] = m["reasoning"]
            elif tcs:
                out["reasoning_content"] = ""
            msgs.append(out)
        elif role == "tool":
            msgs.append({"content": m["text"], "role": "tool", "tool_call_id": m["call_id"]})
        else:
            raise ValueError(f"DeerFlow sends no {role!r} message")
    b: dict[str, Any] = {"messages": msgs, "model": model}
    params = request.get("params") or {}
    for k in ("max_tokens", "reasoning_effort"):
        if k in params:
            b[k] = params[k]
    b["stream"] = True
    if "temperature" in params:
        b["temperature"] = params["temperature"]
    if request.get("tools"):
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"]}} for t in request["tools"]]
    if "top_p" in params:
        b["top_p"] = params["top_p"]
    b.update(json.loads(json.dumps(EXTRA_BODY)))
    return b


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# ---------------------------------------------------------------- the answer

class AnswerError(Exception):
    """An answer DeerFlow's model can't read (the copy stops there)."""


@dataclass
class Reply:
    text: str = ""
    reasoning: str | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)   # {id, name, arguments}
    finish: str | None = None
    usage_total: int | None = None
    model_provider: str | None = None
    done: bool = False


def _merge_str(old: str | None, new: str, keep_equal: bool) -> str:
    if old is None:
        return new
    if keep_equal and old == new:
        return old
    return old + new


def parse(text: str) -> Reply:
    objs, done = sse.objects(text)
    if not objs:
        raise AnswerError("no chunk in the answer")
    out = Reply(done=done)
    slots: dict[int, dict[str, Any]] = {}
    for chunk in objs:
        if isinstance(chunk.get("error"), dict):
            raise AnswerError(f"an error chunk: {chunk['error']}")
        choices = chunk.get("choices") or []
        provider = "deepseek" if choices else "openai"
        out.model_provider = provider if out.model_provider is None else _merge_str(out.model_provider, provider, True)
        usage = chunk.get("usage")
        if isinstance(usage, dict) and isinstance(usage.get("total_tokens"), int):
            out.usage_total = usage["total_tokens"]
        if not choices:
            continue
        c = choices[0]
        if isinstance(c.get("finish_reason"), str):
            out.finish = c["finish_reason"]
        d = c.get("delta") or {}
        if isinstance(d.get("content"), str):
            out.text += d["content"]
        r = d.get("reasoning_content")
        if r is None:
            r = d.get("reasoning")
        if isinstance(r, str):
            out.reasoning = (out.reasoning or "") + r
        for tc in d.get("tool_calls") or []:
            i = int(tc.get("index") or 0)
            s = slots.setdefault(i, {"id": None, "name": None, "arguments": ""})
            fn = tc.get("function") or {}
            if isinstance(tc.get("id"), str):
                s["id"] = _merge_str(s["id"], tc["id"], True)
            if isinstance(fn.get("name"), str):
                s["name"] = _merge_str(s["name"], fn["name"], False)
            if isinstance(fn.get("arguments"), str):
                s["arguments"] += fn["arguments"]
    out.calls = [slots[i] for i in sorted(slots)]
    return out


def args_of(call: dict[str, Any]) -> dict[str, Any]:
    """The call's args as LangChain reads them (init_tool_calls: parse_partial_json; complete JSON here)."""
    raw = call["arguments"]
    if not raw:
        return {}
    try:
        v = json.loads(raw, strict=False)
    except ValueError as e:
        raise AnswerError(f"call {call['id']}: arguments that aren't JSON (an invalid tool call; not covered): {e}")
    if not isinstance(v, dict):
        raise AnswerError(f"call {call['id']}: arguments that aren't an object (not covered)")
    return v


def to_fausth(r: Reply) -> dict[str, Any]:
    out: dict[str, Any] = {"text": r.text}
    if r.reasoning:
        out["reasoning"] = r.reasoning
    calls = []
    for c in r.calls:
        if not c["id"] or not c["name"]:
            raise AnswerError(f"a call without id or name: {c} (not covered)")
        calls.append({"tool": c["name"], "call_id": c["id"], "args": args_of(c), "raw": c["arguments"]})
    if calls:
        out["tool_calls"] = calls
    if r.finish:
        out["finish"] = r.finish
    return out
