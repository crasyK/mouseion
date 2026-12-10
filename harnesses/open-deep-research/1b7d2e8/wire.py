"""Open Deep Research's wire (1b7d2e80db9f, its uv.lock: langchain-openai 1.1.14, openai 2.32.0, httpx 0.28.1): what
`ChatOpenAI` (init_chat_model("openai:<model>")) sends to `$OPENAI_BASE_URL/chat/completions` and how it reads the
answer (research/open-deep-research-versions/request-assembly.md).

The body, as BaseChatOpenAI._get_request_payload and the SDK write it: `messages`, `model`, `max_completion_tokens`
(the stage's max_tokens; langchain-openai renames it), `response_format` (the brief's structured output, through
`chat.completions.parse`), `stream: false`, `tools` (bind_tools; no tool_choice, no parallel_tool_calls), serialised
by httpx: `json.dumps(ensure_ascii=False, separators=(",", ":"), allow_nan=False)`. Messages
(_convert_message_to_dict): `{"content", "role"}`; an assistant message with calls has `content` null when its text is
"" and `tool_calls` `[{"type", "id", "function": {"name", "arguments"}}]`, the arguments written
`json.dumps(args, ensure_ascii=False)` (gap 7); a tool message `{"content", "role", "tool_call_id"}` (its name dropped),
`content` the result's text, or for an MCP tool the list of LangChain text blocks `[{"type": "text", "text": …}]`
(gap 6: the runner gives those per call id). No reasoning goes back. A tool message group follows ODR's order, not the
log's (gap 3): in the supervisor, think_tool results first, then ConductResearch results, each in call order.

Ported from Open Deep Research and LangChain (MIT License, Copyright (c) 2025 LangChain; langchain-openai MIT,
Copyright (c) LangChain, Inc.).
"""
from __future__ import annotations

import json
from typing import Any, Callable


def body(request: dict[str, Any], model: str, *, parts: Callable[[dict[str, Any]], Any] | None = None,
         order: Callable[[list[dict[str, Any]], list[str]], list[dict[str, Any]]] | None = None) -> dict[str, Any]:
    """The neutral request (spec §9) as ODR's body. `parts(message)`: an MCP result's content blocks, or None for a
    text result (given the neutral tool message). A call's arguments are the engine's argument text (`argument_text:
    {form: python_dumps, ascii: false}`: ODR's json.dumps(args, ensure_ascii=False)). The request's `response_format`
    goes out as openai's json_schema form. `order(tool_messages, call_ids)`: ODR's order of one reply's tool messages."""
    msgs: list[dict[str, Any]] = []
    if request.get("system"):
        msgs.append({"content": request["system"], "role": "system"})
    items = request["messages"]
    i = 0
    while i < len(items):
        m = items[i]
        role = m["role"]
        if role == "assistant":
            tcs = m.get("tool_calls") or []
            out: dict[str, Any] = {"content": m.get("text", "")}
            out["role"] = "assistant"
            if tcs:
                out["content"] = out["content"] or None
                out["tool_calls"] = [{"type": "function", "id": c["call_id"],
                                      "function": {"name": c["tool"],
                                                   "arguments": c["args_text"] if "args_text" in c
                                                   else json.dumps(c["args"], ensure_ascii=False)}}
                                     for c in tcs]
            msgs.append(out)
            j = i + 1
            group = []
            while j < len(items) and items[j]["role"] == "tool":
                group.append(items[j])
                j += 1
            if order and group:
                group = order(group, [c["call_id"] for c in tcs])
            for t in group:
                content = parts(t) if parts else None
                msgs.append({"content": t["text"] if content is None else content, "role": "tool",
                             "tool_call_id": t["call_id"]})
            i = j
            continue
        if role == "tool":
            content = parts(m) if parts else None
            msgs.append({"content": m["text"] if content is None else content, "role": "tool",
                         "tool_call_id": m["call_id"]})
        elif role in ("user", "system", "developer"):
            if "parts" in m:
                raise ValueError("ODR sends no user message with parts")
            msgs.append({"content": m["text"], "role": "user" if role == "user" else role})
        else:
            raise ValueError(f"unknown message role {role!r}")
        i += 1
    b: dict[str, Any] = {"messages": msgs, "model": model}
    params = request.get("params") or {}
    if params.get("max_tokens") is not None:
        b["max_completion_tokens"] = params["max_tokens"]
    rf = params.get("response_format")
    if rf is not None:   # openai.lib._parsing's type_to_response_format_param: schema, name, strict
        b["response_format"] = {"type": "json_schema", "json_schema": {
            "schema": rf["schema"], "name": rf["name"], **({"strict": rf["strict"]} if "strict" in rf else {})}}
    b["stream"] = False
    if request.get("tools"):
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"]}} for t in request["tools"]]
    return b


def supervisor_order(group: list[dict[str, Any]], call_ids: list[str]) -> list[dict[str, Any]]:
    """supervisor_tools' order: the think_tool results, then the ConductResearch results (the allowed ones, then those
    over max_concurrent_research_units), each in call order; results of other tools ODR never writes."""
    pos = {cid: n for n, cid in enumerate(call_ids)}
    think = sorted((t for t in group if t["tool"] == "think_tool"), key=lambda t: pos.get(t["call_id"], 0))
    research = sorted((t for t in group if t["tool"] == "ConductResearch"), key=lambda t: pos.get(t["call_id"], 0))
    return think + research


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


# ---------------------------------------------------------------- the answer

SDK_RETRIED = {408, 409, 429}   # openai's _should_retry, besides >= 500 and no answer (max_retries 2)


def sdk_retried(status: int | None) -> bool:
    return not status or status in SDK_RETRIED or status >= 500


def status_error(status: int, text: str) -> str:
    """str() of the OpenAI SDK's APIStatusError (openai 2.32.0 _base_client._make_status_error_from_response): the
    parsed JSON body's repr after the status, else the raw text alone."""
    err_text = text.strip()
    try:
        b = json.loads(err_text)
    except Exception:  # noqa: BLE001
        return err_text or f"Error code: {status}"
    return f"Error code: {status} - {b}"


def token_limit(status: int, text: str) -> bool:
    """utils.is_token_limit_exceeded(e, "openai:<model>") for the SDK's error: a BadRequestError (400) whose text holds
    'token', 'context', 'length', 'maximum context' or 'reduce'; or an APIStatusError whose `code` is
    'context_length_exceeded' or whose `type` is 'invalid_request_error' (the SDK sets both from the body's `error`)."""
    msg = status_error(status, text).lower()
    if status == 400 and any(k in msg for k in ("token", "context", "length", "maximum context", "reduce")):
        return True
    try:
        err = json.loads(text).get("error")
    except Exception:  # noqa: BLE001
        err = None
    if isinstance(err, dict):
        return err.get("code") == "context_length_exceeded" or err.get("type") == "invalid_request_error"
    return False


def message(text: str) -> dict[str, Any]:
    return json.loads(text)["choices"][0]["message"]


def to_fausth(m: dict[str, Any]) -> dict[str, Any]:
    """The engine's response (spec §14). LangChain keeps `content` ("" for null) and the calls whose arguments
    json.loads(strict=False) reads as an object (others become invalid_tool_calls, gap 23); reasoning_content is kept
    as reasoning but never sent back."""
    content = m.get("content")
    out: dict[str, Any] = {"text": content if isinstance(content, str) else ""}
    if isinstance(m.get("reasoning_content"), str):
        out["reasoning"] = m["reasoning_content"]
    calls = []
    for tc in m.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw = fn.get("arguments")
        call: dict[str, Any] = {"tool": fn.get("name") if isinstance(fn.get("name"), str) else ""}
        try:
            args = json.loads(raw, strict=False) if isinstance(raw, str) and raw.strip() else {}
            if not isinstance(args, dict):
                raise ValueError("not an object")
            call["args"], call["raw"] = args, raw
        except ValueError as e:
            call["malformed"], call["parse_error"] = raw if isinstance(raw, str) else json.dumps(raw), str(e)
        if isinstance(tc.get("id"), str) and tc["id"]:
            call["call_id"] = tc["id"]
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    return out
