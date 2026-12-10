"""fx 0.0.16's Chat Completions wire, as Harbor 0.27.0 runs it (a configured `openai-chat-completions` provider): the
request body fx's Zig writer produces from the engine's neutral request, and fx's stream reducer for the answer.

Ported from fx (Apache-2.0, Copyright 2025 Vercel, Inc.): src/gateway/chat_completions_protocol.zig (write_request,
write_replay, Reducer), src/gateway/tool_call_ids.zig (Projection). Research: research/fx-versions/request-assembly.md.

The bytes: fx writes the envelope by hand in fixed key orders and every string with Zig's std.json.Stringify, which
for valid Unicode writes exactly what `json.dumps(v, ensure_ascii=False, separators=(",", ":"))` writes (`\\b \\t \\n
\\f \\r`, other controls as lowercase `\\u00XX`, DEL, `/` and all non-ASCII raw). So this module builds dicts in fx's
key order and dumps them. Numbers occur only in the tool schemas (integers).

What fx's history holds that the engine's request doesn't: each reply's provider fields as received (`reasoning`,
`reasoning_content`, `reasoning_details`, each kept with its presence: absent, null or a value), which fx sends back
under their own names in that fixed order. The host keeps them per reply (`Notes`), and `main_body` checks that the
engine's assistant message agrees with the reply it was given.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

# fx's session_start contexts as the engine renders them (§9.1, §9.2): prompt, then "\n\n" + wrapper per hook.
REASONING_FIELDS = ("reasoning", "reasoning_content")  # chat_completions_protocol.zig reasoning_fields
_PORTABLE = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
_NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}\Z")  # validate_name (max_name_bytes)

# The four prompts of fx's stream recovery (orchestrator.zig appendRecoveryConversationContext): a user message added
# to the re-sent request only, after a stream broke with partial output (NOTES.md gap 9).
RECOVERY_PROMPTS = (
    "The previous response was interrupted. Restart that response from the beginning using the completed tool results above. Do not repeat completed tool actions.",
    "The previous response ended during an incomplete tool call. fx did not execute that call. Recreate it only if it is still needed.",
    "Continue from the confirmed tool result above without repeating the tool.",
    "Reconcile the available tool evidence above before continuing. Do not repeat the tool unless the evidence proves it is safe.",
)


def dumps(body: Any) -> str:
    """fx's bytes for a body built in its key order (request-assembly.md §6)."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- the answer: fx's Reducer

class StreamError(Exception):
    """A stream fx's reducer rejects (its error names: IncompleteStream, OutputTruncated, ProviderError, …)."""


@dataclass
class Reply:
    content: str | None                       # None when no text arrived (fx sends `null`)
    replay: dict[str, Any] | None             # provider fields in fx's order, None when none arrived
    calls: list[dict[str, str]]               # {id, name, arguments} in index order
    finish: str
    usage: dict[str, Any] | None
    streamed_text: str = ""                    # content as streamed (for recovery evidence)
    saw_tool_start: bool = False


@dataclass
class Partial:
    """What a stream carried before it failed (for fx's recovery evidence)."""
    text: str = ""
    saw_tool_start: bool = False


def _events(text: str) -> list[str]:
    """SSE `data:` payloads (sse.zig: one event per blank-line-separated block; data lines joined with \\n)."""
    out, data = [], []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line == "":
            if data:
                out.append("\n".join(data))
                data = []
            continue
        if line.startswith(":"):
            continue
        k, _, v = line.partition(":")
        if v.startswith(" "):
            v = v[1:]
        if k == "data":
            data.append(v)
    if data:
        out.append("\n".join(data))
    return out


def parse_stream(text: str) -> tuple[Reply | None, StreamError | None, Partial]:
    """fx's Reducer over a recorded or received event stream: the completion, or the error fx's reducer raises (with
    what had arrived)."""
    content: list[str] = []
    reasoning: dict[str, list[str] | None] = {}       # field -> pieces (None: present as null only)
    details: list[Any] | None = None
    details_present = False
    tools: list[dict[str, Any]] = []
    finish: str | None = None
    usage: dict[str, Any] | None = None
    done = False
    ident: dict[str, str] = {}
    part = Partial()

    def fail(name: str) -> tuple[None, StreamError, Partial]:
        part.text = "".join(content)
        return None, StreamError(name), part

    for data in _events(text):
        if done:
            return fail("StreamClosed")
        if data == "[DONE]":
            if finish is None:
                return fail("IncompleteStream")
            done = True
            continue
        try:
            root = json.loads(data)
        except ValueError:
            return fail("InvalidChunk")
        if not isinstance(root, dict):
            return fail("InvalidChunk")
        if root.get("error") is not None:
            return fail("ProviderError")
        for k in ("id", "model"):
            v = root.get(k)
            if v is None:
                continue
            if not isinstance(v, str) or not v:
                return fail("InvalidChunk")
            if ident.setdefault(k, v) != v:
                return fail("ConflictingIdentity")
        choices = root.get("choices")
        if not isinstance(choices, list) or len(choices) > 1:
            return fail("InvalidChunk")
        if not choices:
            if finish is None or not isinstance(root.get("usage"), dict):
                return fail("InvalidChunk")
            usage = root["usage"]
            continue
        choice = choices[0]
        if not isinstance(choice, dict) or choice.get("index") != 0 or not isinstance(choice.get("delta"), dict):
            return fail("InvalidChunk")
        delta = choice["delta"]
        if finish is not None:  # after the finish: only role/empty content and usage
            if choice.get("finish_reason") != finish or not isinstance(root.get("usage"), dict):
                return fail("InconsistentFinishReason")
            usage = root["usage"]
            continue
        if delta.get("role") is not None and delta["role"] != "assistant":
            return fail("InvalidChunk")
        if delta.get("function_call") is not None or delta.get("audio") is not None:
            return fail("InvalidChunk")
        for k in REASONING_FIELDS:
            if k not in delta:
                continue
            v = delta[k]
            if v is None:
                reasoning.setdefault(k, None)
                continue
            if not isinstance(v, str):
                return fail("InvalidChunk")
            if reasoning.get(k) is None:
                reasoning[k] = []
            reasoning[k].append(v)
        if "reasoning_details" in delta:
            v = delta["reasoning_details"]
            details_present = True
            if v is not None:
                if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
                    return fail("InvalidChunk")
                details = (details or []) + v
        if delta.get("content") is not None:
            if not isinstance(delta["content"], str):
                return fail("InvalidChunk")
            content.append(delta["content"])
        if delta.get("refusal"):
            return fail("Refused")
        if delta.get("tool_calls") is not None:
            tcs = delta["tool_calls"]
            if not isinstance(tcs, list):
                return fail("InvalidChunk")
            for tc in tcs:
                i = tc.get("index") if isinstance(tc, dict) else None
                if not isinstance(i, int) or i < 0:
                    return fail("InvalidChunk")
                while len(tools) <= i:
                    tools.append({"id": None, "name": [], "arguments": []})
                t = tools[i]
                part.saw_tool_start = True
                if tc.get("type") is not None and tc["type"] != "function":
                    return fail("InvalidChunk")
                if tc.get("id") is not None:
                    if t["id"] is not None and t["id"] != tc["id"]:
                        return fail("ConflictingIdentity")
                    t["id"] = tc["id"]
                fn = tc.get("function")
                if isinstance(fn, dict):
                    if fn.get("name") is not None:
                        t["name"].append(fn["name"])
                    if fn.get("arguments") is not None:
                        t["arguments"].append(fn["arguments"])
        if isinstance(root.get("usage"), dict):
            usage = root["usage"]
        fr = choice.get("finish_reason")
        if fr is not None:
            if fr not in ("stop", "tool_calls", "length", "content_filter"):
                return fail("InvalidFinishReason")
            finish = fr
    if not done:
        return fail("IncompleteStream")
    if finish == "length":
        return fail("OutputTruncated")
    if finish == "content_filter":
        return fail("ContentFiltered")
    if (finish == "tool_calls") != bool(tools):
        return fail("InconsistentFinishReason")
    calls = []
    for t in tools:
        name = "".join(t["name"])
        if t["id"] is None:
            return fail("InvalidToolCallId")
        if not _NAME.match(name):
            return fail("InvalidToolName")
        calls.append({"id": t["id"], "name": name, "arguments": "".join(t["arguments"])})
    replay: dict[str, Any] | None = None
    if reasoning or details_present:
        replay = {}
        for k in REASONING_FIELDS:
            if k in reasoning:
                replay[k] = None if reasoning[k] is None else "".join(reasoning[k])
        if details_present:
            replay["reasoning_details"] = details
    text = "".join(content)
    return Reply(text or None, replay, calls, finish, usage, text, bool(tools)), None, part


def reasoning_text(replay: dict[str, Any] | None) -> str | None:
    """The reasoning the engine logs for a reply: the text of `reasoning_content`, else `reasoning` (KIT streams
    `reasoning_content` only)."""
    if not replay:
        return None
    for k in ("reasoning_content", "reasoning"):
        if isinstance(replay.get(k), str):
            return replay[k]
    return None


# ---------------------------------------------------------------- the request body

@dataclass
class WireConfig:
    model: str  # FX_MODEL as sent (the request's `model`)


@dataclass
class Notes:
    """Per assistant message of the conversation the engine renders, in order: the reply's provider fields as fx
    stored them (None when the reply had none)."""
    replays: list[dict[str, Any] | None] = field(default_factory=list)


class WireMismatch(Exception):
    """The engine's assistant entry and the reply fx would send back disagree (a rebuild bug)."""


def _projection(messages: list[dict[str, Any]]) -> dict[str, str]:
    """tool_call_ids.zig Projection: when any id isn't portable, each non-portable id of an assistant message without
    provider replay becomes fx_<first 20 bytes of sha256(id) in hex>_<attempt>; replayed messages keep theirs."""
    ids: dict[str, str] = {}
    needed = False
    for m in messages:
        if m["role"] == "tool":
            needed = needed or not _PORTABLE.match(m["tool_call_id"])
        if m["role"] == "assistant":
            for c in m.get("tool_calls", []):
                needed = needed or not _PORTABLE.match(c["id"])
    if not needed:
        return {}
    for m in messages:
        for i in ([c["id"] for c in m.get("tool_calls", [])] if m["role"] == "assistant" else
                  [m["tool_call_id"]] if m["role"] == "tool" else []):
            ids.setdefault(i, i)
    for m in messages:
        if m["role"] != "assistant" or m.get("_replay"):
            continue
        for c in m.get("tool_calls", []):
            if _PORTABLE.match(ids[c["id"]]):
                continue
            hexd = hashlib.sha256(c["id"].encode()).hexdigest()[:40]
            for attempt in range(len(ids) + 1):
                cand = f"fx_{hexd}_{attempt}"
                if cand not in ids:
                    ids[cand] = cand
                    ids[c["id"]] = cand
                    break
    return {k: v for k, v in ids.items() if k != v}


def _args_text(call: dict[str, Any]) -> str:
    """A call's argument text as the engine's request carries it (§9.4), except that fx sends `{}` for a text that
    isn't a JSON object (session_json.zig; Fausth 0.7.3's `as_sent` keeps such a text as the model sent it)."""
    if "args_text" not in call:
        return json.dumps(call["args"], ensure_ascii=False, separators=(",", ":"))
    try:
        ok = isinstance(json.loads(call["args_text"]), dict)
    except ValueError:
        ok = False
    return call["args_text"] if ok else "{}"


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    """fx's build_request for a configured Chat Completions provider: {"model","stream":true,"stream_options":
    {"include_usage":true},"messages","tools"}; no tool_choice, no parallel_tool_calls, no max_tokens (no window
    configured), no reasoning effort (the writer has none). Messages: the instruction lane (the prompt, then the
    context messages, §9.3) as `system` messages, then the conversation."""
    msgs: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    k = 0
    for m in request["messages"]:
        if m["role"] == "system":
            msgs.append({"role": "system", "content": m["text"]})
        elif m["role"] == "user":
            msgs.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            if k >= len(notes.replays):
                raise WireMismatch(f"no reply kept for assistant message {k + 1}")
            replay = notes.replays[k]
            k += 1
            if m.get("reasoning") != reasoning_text(replay):
                raise WireMismatch(f"assistant message {k}: the engine's reasoning differs from the reply's")
            calls = m.get("tool_calls") or []
            if not m.get("text") and not calls and not replay:
                continue  # empty assistant messages are skipped
            out: dict[str, Any] = {"role": "assistant", "content": m.get("text") or None}
            if replay:
                out.update(replay)
            if calls:
                out["tool_calls"] = [{"id": c["call_id"], "type": "function",
                                      "function": {"name": c["tool"], "arguments": _args_text(c)}} for c in calls]
            out["_replay"] = bool(replay)
            msgs.append(out)
        else:
            msgs.append({"role": "tool", "content": m["text"], "tool_call_id": m["call_id"]})
    alias = _projection(msgs)
    for m in msgs:
        m.pop("_replay", None)
        if alias:
            if m["role"] == "tool" and m["tool_call_id"] in alias:
                m["tool_call_id"] = alias[m["tool_call_id"]]
            for c in m.get("tool_calls", []):
                c["id"] = alias.get(c["id"], c["id"])
    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["input"]}} for t in request["tools"]]
    body: dict[str, Any] = {"model": cfg.model, "stream": True, "stream_options": {"include_usage": True},
                            "messages": msgs}
    if tools:
        body["tools"] = tools
    return body


def with_recovery_prompt(body: dict[str, Any], prompt: str) -> dict[str, Any]:
    """The request fx re-sends after a stream broke with partial output: the same, plus the recovery prompt last."""
    return {**body, "messages": body["messages"] + [{"role": "user", "content": prompt}]}


def to_fausth(reply: Reply, malformed: dict[str, str] | None = None) -> dict[str, Any]:
    """The engine's response (spec §14): the text, the reasoning, the calls with the provider's ids and raw argument
    text (`as_sent`), the finish reason. A call whose text isn't JSON (or isn't an object: fx's argument_integrity
    non_object_json) is `malformed`; its `parse_error` is fx's failure text (`malformed` maps call ids to it)."""
    out: dict[str, Any] = {"text": reply.content or ""}
    r = reasoning_text(reply.replay)
    if r is not None:
        out["reasoning"] = r
    calls = []
    for c in reply.calls:
        call: dict[str, Any] = {"tool": c["name"], "call_id": c["id"]}
        try:
            args = json.loads(c["arguments"])
            ok = isinstance(args, dict)
        except ValueError:
            ok = False
        if ok:
            call["args"], call["raw"] = args, c["arguments"]
        else:
            call["malformed"] = c["arguments"]
            call["parse_error"] = (malformed or {}).get(c["id"], "")
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.usage is not None:
        out["usage"] = reply.usage
    out["finish"] = reply.finish
    return out
