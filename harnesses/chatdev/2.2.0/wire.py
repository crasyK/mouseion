"""ChatDev 2.2.0's wire: what OpenAIProvider (runtime/node/agent/providers/openai_provider.py) sends with the OpenAI SDK
2.26.0 (its uv.lock): `POST <BASE_URL>/responses`, not streamed, one JSON body written by the SDK's `openapi_dumps`
(compact, non-ASCII raw), members in the order `responses.create` lists them.

    {"input": [...], "model": "<id>", "temperature": 0.7, "tool_choice": "auto", "tools": [...]}

`input` is the agent's timeline (research/chatdev-versions/request-assembly.md):
- each message of the node's conversation (the system prompt, then its input queue) as `{role, content: [blocks]}`,
  a text block `input_text`, or `output_text` for an assistant message (`_serialize_message_for_responses`);
- each response's `output` items as the SDK parsed them, sent back as pydantic dumps them (`exclude_unset`): the
  members the answer had, in the field order of the SDK's models (below), reasoning items included;
- each tool result as `{"type": "function_call_output", "call_id", "output": [{"type": "input_text", "text"}]}`.
Tools: `{"type": "function", "name", "description", "parameters"}` (`ToolSpec.to_openai_dict`).

Ported from OpenBMB/ChatDev v2.2.0 (Apache License 2.0).
"""
from __future__ import annotations

import json
from typing import Any

# The SDK models' field order (openai 2.26.0, openai/types/responses): what model_dump(exclude_unset) writes.
FIELDS = {
    "reasoning": ["id", "summary", "type", "content", "encrypted_content", "status"],
    "message": ["id", "content", "role", "status", "type", "phase"],
    "function_call": ["arguments", "call_id", "name", "type", "id", "namespace", "status"],
}
PART_FIELDS = {
    "output_text": ["annotations", "text", "type", "logprobs"],
    "reasoning_text": ["text", "type"],
    "summary_text": ["text", "type"],
}


def dumps(body: Any) -> str:
    """openapi_dumps: json.dumps(ensure_ascii=False, separators=(",", ":"), allow_nan=False)."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _ordered(obj: dict[str, Any], order: list[str]) -> dict[str, Any]:
    out = {k: obj[k] for k in order if k in obj}
    out.update({k: v for k, v in obj.items() if k not in out})   # extra members (pydantic keeps them, last)
    return out


def output_item(item: dict[str, Any]) -> dict[str, Any]:
    """One output item of a response as the SDK sends it back."""
    t = item.get("type")
    if t not in FIELDS:
        raise ValueError(f"output item of type {t!r} is not covered")
    out = _ordered(item, FIELDS[t])
    for key in ("content", "summary"):
        if isinstance(out.get(key), list):
            out[key] = [_ordered(p, PART_FIELDS.get(p.get("type"), list(p))) if isinstance(p, dict) else p
                        for p in out[key]]
    return out


def message_item(role: str, blocks: list[dict[str, Any]], name: str | None = None,
                 tool_call_id: str | None = None) -> dict[str, Any]:
    """_serialize_message_for_responses: blocks are the message's text blocks ({type, text})."""
    parts = []
    for b in blocks:
        if b.get("type", "text") == "text":
            parts.append({"type": "output_text" if role == "assistant" else "input_text", "text": b.get("text") or ""})
        else:   # _serialize_block's fallback: treated as text, its description
            parts.append({"type": "input_text", "text": b.get("describe", "")})
    if not parts:
        parts = [{"type": "output_text" if role == "assistant" else "input_text", "text": ""}]
    m: dict[str, Any] = {"role": role, "content": parts}
    if name:
        m["name"] = name
    if tool_call_id:
        m["tool_call_id"] = tool_call_id
    return m


def tool_output_item(call_id: str, text: str) -> dict[str, Any]:
    """_serialize_function_call_output_event (output_text; ChatDev_v1's tools return no blocks)."""
    return {"type": "function_call_output", "call_id": call_id, "output": [{"type": "input_text", "text": text}]}


def tool_spec(name: str, description: str, parameters: dict[str, Any]) -> dict[str, Any]:
    return {"type": "function", "name": name, "description": description, "parameters": parameters}


def body(input_items: list[dict[str, Any]], model: str, tools: list[dict[str, Any]],
         params: dict[str, Any]) -> dict[str, Any]:
    """_build_request_payload with params {} (temperature 0.7 from the node file's `request`, tool_choice auto when
    there are tools); the SDK's member order. `timeout` (300) is the SDK's request option, not a body member."""
    b: dict[str, Any] = {"input": input_items or [{"role": "user", "content": [{"type": "input_text", "text": ""}]}],
                         "model": model}
    if params.get("temperature") is not None:
        b["temperature"] = params["temperature"]
    if tools:
        b["tool_choice"] = "auto"
        b["tools"] = tools
    return b


def response(text: str) -> dict[str, Any]:
    """A recorded answer (the proxy's Responses JSON, not streamed)."""
    return json.loads(text)


def deserialize(resp: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """_deserialize_response: (text blocks, calls). Blocks from the assistant `message` items' parts (output_text and
    text as text; anything else as data); calls from `function_call` items: {id, name, arguments}."""
    blocks: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    for item in resp.get("output") or []:
        t = item.get("type")
        if t == "message":
            if (item.get("role") or "assistant") != "assistant":
                continue
            for part in item.get("content") or []:
                pt = part.get("type")
                if pt in ("output_text", "text"):
                    blocks.append({"type": "text", "text": part.get("text") or ""})
                elif pt in ("tool_call", "function_call"):
                    raise ValueError("a call inside a message item is not covered")
                else:
                    blocks.append({"type": "data", "text": str(part.get("text") or ""), "data": part})
        elif t in ("tool_call", "function_call"):
            name = item.get("name") or ""
            if not name:
                continue
            args = item.get("arguments") or ""
            if not isinstance(args, str):
                args = json.dumps(args, ensure_ascii=False)
            cid = item.get("call_id") or item.get("id") or ""
            if not cid:
                raise ValueError("a call without an id is not covered (ChatDev makes one from an md5)")
            calls.append({"id": cid, "name": name, "arguments": args})
        elif t == "image_generation_call":
            raise ValueError("image generation is not covered")
    if not blocks and resp.get("output"):
        # _extract_fallback_text: the SDK's output_text property (the message items' output_text parts joined)
        text = "".join(p.get("text", "") for it in resp["output"] if it.get("type") == "message"
                       for p in it.get("content") or [] if p.get("type") == "output_text")
        if text:
            blocks.append({"type": "text", "text": text})
    return blocks, calls
