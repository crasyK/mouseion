"""Mistral Vibe 3.1.5's wire, as Harbor 0.27.0 runs it: the app server's generic OpenAI adapter
(mistralai_vibe_local_harness/vibe/adapters/generic/_openai_chat.py, _base.py, _execute.py) sending one streamed Chat
Completions request per model call with httpx2.

Ported from Mistral Vibe 3.1.5 (Apache-2.0, Copyright 2025 Mistral AI); changes: written against Fausth's neutral
request and response (spec 0.7.2 §9, §14) instead of Vibe's Core messages. Research: research/mistral-vibe-versions/
(request-assembly.md, tool-results.md).

- The body: `json.dumps(payload, ensure_ascii=False)` (Python's default separators `", "` and `": "`), keys in
  build_chat_payload's order `model, messages, temperature, reasoning_effort, tools, stream, stream_options`.
- Messages: `LLMMessage.model_dump(exclude_none=True)`: system and user `{role, content}`; assistant `{role,
  content?, reasoning_content?, tool_calls?}` with each call `{id, index, function: {name, arguments}, type}`
  (`index` its position among the reply's calls); tool `{role, content, name, tool_call_id}`.
- Reasoning goes back as `reasoning_content` only when the reply streamed it under that key (the provider's
  `reasoning_field_name`); a reply whose reasoning came as vLLM's `reasoning` sends none back.
- Replies are parsed as `LLMMessage.__add__` accumulates them: text and reasoning concatenated, calls by `index`
  (the first chunk's id and name), the last finish reason, the last usage.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from fausth.values import parse_json

# A tool-call id Vibe makes for a call that came without one (_execute.py _tool_call_parts).
MISSING_ID = "tool_call_{index}"


def dumps(body: Any) -> str:
    """httpx2's body as Vibe hands it over: json.dumps with the default separators, UTF-8, no ASCII escapes."""
    return json.dumps(body, ensure_ascii=False)


def json_escape(text: str) -> str:
    """`text` as it stands inside a JSON string written by serde_json (the inside of json.dumps(...,
    ensure_ascii=False), which escapes the same characters: `"`, `\\`, controls)."""
    return json.dumps(text, ensure_ascii=False)[1:-1]


# ---------------------------------------------------------------- the reply

@dataclass
class Call:
    id: str
    index: int            # the stream's index
    name: str
    arguments: str        # as streamed (before Vibe's "{}" for non-objects)


@dataclass
class Reply:
    text: str = ""                    # LLMMessage.content, "" for none
    reasoning: str = ""               # the reasoning streamed under the provider's reasoning field
    other_reasoning: str = ""         # reasoning under another key (vLLM's `reasoning`): logged, never sent back
    calls: list[Call] = field(default_factory=list)   # named calls, in index order of first appearance
    nameless: int = 0                 # calls without a name (dropped; all of them nameless → retried)
    finish: str | None = None
    usage: dict[str, Any] | None = None
    output: bool = False              # any content, reasoning or call arrived
    done: bool = False                # the stream ended with [DONE]
    error_payload: bool = False
    chunks: int = 0                   # data payloads parsed


def parse_stream(text: str, reasoning_field: str = "reasoning_content") -> Reply:
    """Vibe's SSE reading (_stream_json_chunks, iter_sse_lines) and accumulation (LLMMessage.__add__)."""
    r = Reply()
    calls: dict[int, dict[str, Any]] = {}
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line in lines:
        s = line.strip()
        if s == "" or line.startswith(":") or s in ("event: ping", "event:ping"):
            continue
        key, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if key != "data":
            continue
        if value.strip() == "[DONE]":
            r.done = True
            break
        data = json.loads(value.strip())
        r.chunks += 1
        if "error" in data:
            r.error_payload = True
        if isinstance(data.get("usage"), dict):
            r.usage = {**(r.usage or {}), **data["usage"]}
        choices = data.get("choices") or []
        if not choices:
            continue
        choice = choices[0]
        delta = choice.get("delta") if "delta" in choice else choice.get("message") or {}
        if choice.get("finish_reason") is not None:
            r.finish = str(choice["finish_reason"])
        content = delta.get("content")
        if isinstance(content, str) and content:
            r.text += content
            r.output = True
        reasoning = delta.get(reasoning_field)
        if isinstance(reasoning, str) and reasoning:
            r.reasoning += reasoning
            r.output = True
        for other in ("reasoning", "reasoning_content"):
            if other != reasoning_field and isinstance(delta.get(other), str) and delta[other]:
                r.other_reasoning += delta[other]
        for tc in delta.get("tool_calls") or []:
            r.output = True
            i = tc.get("index")
            if i is None:
                raise ValueError("Tool call chunk missing index")
            fn = tc.get("function") or {}
            if i not in calls:
                calls[i] = {"id": tc.get("id"), "index": i, "name": fn.get("name"), "arguments": fn.get("arguments") or ""}
            else:
                c = calls[i]
                if fn.get("name") and not c["name"]:
                    c["name"] = fn["name"]
                c["arguments"] += fn.get("arguments") or ""
    for pos, c in enumerate(calls.values()):
        if not c["name"]:
            r.nameless += 1
            continue
        cid = c["id"] or MISSING_ID.format(index=c["index"] if c["index"] is not None else pos)
        r.calls.append(Call(cid, c["index"], c["name"], c["arguments"] or "{}"))
    if not (r.reasoning or r.other_reasoning or r.text or r.calls):
        r.text = " "  # _to_completion_result: a reply without parts gets the text part " "
    return r


def retryable(r: Reply) -> str | None:
    """Why Vibe's retry policy sends the same body again (adapters/_retry.py, _execute.py), or None: a stream
    without any chunk (EmptyProviderResponse, at most 2 retries) or without a finish reason
    (IncompleteProviderStream), only nameless calls (UnusableToolCalls, 1). A stream of chunks without output is
    an answer: the text " " (it ends a headless run)."""
    if not r.chunks:
        return "empty reply"
    if r.finish is None:
        return "stream ended without a finish reason"
    if r.nameless and not r.calls:
        return "only nameless tool calls"
    return None


def wire_arguments(raw: str) -> str:
    """protocol.py tool_call_wire_arguments: the streamed text when it is a JSON object, else "{}"."""
    try:
        value = json.loads(raw)
    except ValueError:
        return "{}"
    return raw if isinstance(value, dict) else "{}"


def to_fausth(r: Reply, parse_error: dict[str, str]) -> dict[str, Any]:
    """The engine's response (spec §14). A call whose text isn't JSON is `malformed` with Vibe's whole error message
    as `parse_error` (the `malformed_arguments` text is `{parse_error:json}` inside Vibe's envelope);
    `parse_error` maps a call id to that message (replay: the recorded one; live: invalid_json_reason)."""
    out: dict[str, Any] = {"text": r.text}
    reasoning = r.reasoning or r.other_reasoning
    if reasoning:
        out["reasoning"] = reasoning
    calls = []
    for c in r.calls:
        call: dict[str, Any] = {"tool": c.name, "call_id": c.id}
        try:
            call["args"], call["raw"] = parse_json(c.arguments), c.arguments
        except ValueError:
            call["malformed"] = c.arguments
            call["parse_error"] = parse_error.get(c.id) or invalid_json_reason(c.arguments)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if r.usage is not None:
        out["usage"] = r.usage
    if r.finish is not None:
        out["finish"] = r.finish
    return out


# ---------------------------------------------------------------- Vibe's error messages (live; replay reads them)

def serde_error(text: str) -> str:
    """serde_json's message for `text` (approximated from CPython's parser: the common cases)."""
    try:
        json.loads(text)
        return ""
    except json.JSONDecodeError as e:
        pos = e.pos
        line = text.count("\n", 0, pos) + 1
        col = pos - (text.rfind("\n", 0, pos) + 1) + 1
        if pos >= len(text.rstrip()):
            kind = "an object" if text.lstrip().startswith("{") else "a value"
            n = len(text)
            line = text.count("\n") + 1
            col = n - (text.rfind("\n") + 1)
            return f"EOF while parsing {kind} at line {line} column {col}"
        if e.msg.startswith("Extra data"):
            return f"trailing characters at line {line} column {col}"
        if e.msg.startswith("Expecting ',' delimiter"):
            return f"expected `,` or `}}` at line {line} column {col}"
        if e.msg.startswith("Expecting property name"):
            return f"key must be a string at line {line} column {col}"
        if e.msg.startswith("Expecting ':'"):
            return f"expected `:` at line {line} column {col}"
        return f"expected value at line {line} column {col}"


def invalid_json_reason(raw: str) -> str:
    """tools/execution/batch.rs invalid_json_arguments_reason (the engine escapes it for the envelope: `{parse_error:json}`)."""
    error = serde_error(raw)
    reason = (f"tool arguments are not valid JSON ({error}). Send the arguments as one JSON object that matches the "
              "tool's input schema.")
    if error.startswith("EOF while parsing"):
        reason += " The arguments end early; if they were cut off, split long content into several smaller tool calls."
    return reason


def schema_reasons(schema: dict[str, Any], args: Any) -> str:
    """The jsonschema crate's first message as Core writes it (tools/arguments.rs: `at <pointer>: <message>`),
    approximated for the common cases (type, required, unknown member; a violation at the root has
    no `at` part, as in a recorded `"command" is a required property`); the engine escapes it (`{reasons:json}`)."""
    def kind(v: Any) -> str:
        return {dict: "object", list: "array", str: "string", bool: "boolean", type(None): "null"}.get(
            type(v), "integer" if isinstance(v, int) else "number")
    msg = "does not match the input schema"
    if not isinstance(args, dict):
        msg = f"{json.dumps(args, ensure_ascii=False)} is not of type \"object\""
    else:
        props = schema.get("properties") or {}
        for name in schema.get("required") or []:
            if name not in args:
                msg = f"\"{name}\" is a required property"
                break
        else:
            for k, v in args.items():
                t = (props.get(k) or {}).get("type")
                if isinstance(t, str) and not (kind(v) == t or (t == "number" and kind(v) == "integer")):
                    msg = f"at /{k}: {json.dumps(v, ensure_ascii=False)} is not of type \"{t}\""
                    break
                if k not in props and schema.get("additionalProperties") is False:
                    msg = f"Additional properties are not allowed ('{k}' was unexpected)"
                    break
    return msg


# ---------------------------------------------------------------- the request body

@dataclass
class WireConfig:
    model: str
    temperature: float = 0.2          # Harbor's VibeOptions.temperature
    effort: str = "high"              # the model's `thinking` as reasoning_effort
    reasoning_field: str = "reasoning_content"


class Notes:
    """What Vibe's history holds that the engine's request doesn't: per assistant reply, whether its reasoning
    goes back (streamed under the provider's reasoning field) and its calls' stream positions."""

    def __init__(self) -> None:
        self.by_key: dict[str, dict[str, Any]] = {}

    @staticmethod
    def key(text: str, reasoning: str | None, call_ids: list[str]) -> str:
        return json.dumps([text, reasoning, call_ids], ensure_ascii=False)

    def keep(self, r: Reply, logged_reasoning: str | None) -> None:
        self.by_key[self.key(r.text, logged_reasoning, [c.id for c in r.calls])] = {
            "send_reasoning": bool(r.reasoning)}

    def of(self, m: dict[str, Any]) -> dict[str, Any]:
        k = self.key(m.get("text", ""), m.get("reasoning"), [c["call_id"] for c in m.get("tool_calls") or []])
        return self.by_key.get(k, {"send_reasoning": True})


def assistant_message(m: dict[str, Any], notes: Notes) -> dict[str, Any]:
    out: dict[str, Any] = {"role": "assistant"}
    if m.get("text"):
        out["content"] = m["text"]
    if m.get("reasoning") and notes.of(m)["send_reasoning"]:
        out["reasoning_content"] = m["reasoning"]
    calls = m.get("tool_calls") or []
    if calls:
        out["tool_calls"] = [{"id": c["call_id"], "index": i,
                              "function": {"name": c["tool"], "arguments": _args_text(c)}, "type": "function"}
                             for i, c in enumerate(calls)]
    return out


def _args_text(call: dict[str, Any]) -> str:
    """The engine's argument text (§9.4: as_sent), through Vibe's "{}" for a non-object."""
    text = call["args_text"] if "args_text" in call else json.dumps(call["args"], ensure_ascii=False, separators=(",", ":"))
    return wire_arguments(text)


def wire_messages(request: dict[str, Any], notes: Notes) -> list[dict[str, Any]]:
    """The engine's neutral request as Vibe's message list."""
    out: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    for m in request["messages"]:
        if m["role"] == "assistant":
            out.append(assistant_message(m, notes))
        elif m["role"] == "tool":
            out.append({"role": "tool", "content": m["text"], "name": m["tool"], "tool_call_id": m["call_id"]})
        elif m["role"] == "user":
            out.append({"role": "user", "content": m["text"]})
        else:
            raise ValueError(f"Vibe sends no {m['role']} message after the system prompt")
    return out


def tools_of(request: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input"]}} for t in request["tools"]]


def body(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None, cfg: WireConfig,
         effort: str | None = None) -> dict[str, Any]:
    """build_chat_payload + finalize_chat_request (streamed, usage included)."""
    b: dict[str, Any] = {"model": cfg.model, "messages": messages, "temperature": cfg.temperature,
                         "reasoning_effort": effort if effort is not None else cfg.effort}
    if tools:
        b["tools"] = tools
    b["stream"] = True
    b["stream_options"] = {"include_usage": True}
    return b


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    return body(wire_messages(request, notes), tools_of(request), cfg)
