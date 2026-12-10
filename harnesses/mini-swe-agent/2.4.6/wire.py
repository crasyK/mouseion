"""mini-swe-agent 2.4.6's wire, as Harbor 0.27.0 runs it: LiteLLM 1.111.0 (`openai/` provider, `api_base`) through the
OpenAI SDK 3.59.0 and httpx 0.28.1, one unstreamed Chat Completions request per step.

Ported from mini-swe-agent (MIT, Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez) and LiteLLM (MIT,
Copyright (c) 2023 Berri AI); research in research/mini-swe-agent-versions/ (request-assembly.md).

What mini-swe-agent's history is: the provider's own reply message, as LiteLLM parsed it and dumps it again
(`response.choices[0].message.model_dump()` minus mini's `extra`), not a rendering of a log. So the assistant message
on the wire is built from the reply (`resend`), and the engine's entry for that reply (text, reasoning, calls) must
agree with it; `main_body` checks that and reports a difference instead of hiding it.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fausth.render import args_text as _args_text
from fausth.values import parse_json

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import chat  # noqa: E402
from mouseion_lib.chat import dumps  # noqa: E402,F401  (how the OpenAI SDK 3.59.0 / httpx 0.28.1 write the body)

# The tool as mini-swe-agent defines it (models/utils/actions_toolcall.py BASH_TOOL); harness.yaml declares the same
# description and schema, and `main_body` writes the engine's tools in this shape.
TOOL_KEYS = ("type", "function")

# litellm.types.utils.Message's fields: a key of the reply's message outside these goes into provider_specific_fields
MESSAGE_FIELDS = frozenset({"content", "role", "refusal", "tool_calls", "function_call", "audio", "images",
                            "reasoning_content", "thinking_blocks", "reasoning_items", "provider_specific_fields",
                            "annotations"})
_THINK = re.compile(r"<(?:think|thinking|budget:thinking)>(.*?)</(?:think|thinking|budget:thinking)>(.*)", re.S)


# ---------------------------------------------------------------- the reply as LiteLLM keeps it and sends it back

def _reasoning_and_content(m: dict[str, Any]) -> tuple[Any, Any]:
    """litellm reasoning_utils.extract_reasoning_content: `reasoning_content`, else `reasoning`, else a leading
    <think>…</think> block in the text."""
    content = m.get("content")
    if "reasoning_content" in m:
        return m["reasoning_content"], content
    if "reasoning" in m:
        return m["reasoning"], content
    if isinstance(content, str) and content:
        hit = _THINK.match(content)
        if hit:
            return hit.group(1), hit.group(2)
    return None, content


def _tool_call(tc: dict[str, Any]) -> dict[str, Any]:
    """ChatCompletionMessageToolCall(**tc).model_dump(): the provider's extra keys first (`index`, …), then
    function {arguments, name}, id, and type `function` when the provider gave none."""
    out = {k: v for k, v in tc.items() if k not in ("function", "id", "type")}
    fn = tc.get("function") or {}
    out["function"] = {"arguments": fn.get("arguments"), "name": fn.get("name")}
    out["id"] = tc.get("id")
    out["type"] = tc.get("type") or "function"
    return out


def resend(m: dict[str, Any]) -> dict[str, Any]:
    """The assistant message mini-swe-agent sends back for a reply message `m` (choices[0].message as the provider
    sent it): litellm convert_to_model_response_object → Message → model_dump(), mini's `extra` removed, then None
    values dropped (common_utils.strip_none_values_from_message) on the way out. Checked against LiteLLM 1.111.0
    itself on 21 reply shapes (checks/litellm_roundtrip.py).

    Unknown keys of `m` go into provider_specific_fields after its own entries; LiteLLM iterates them as a set, so
    with two or more their order varies from process to process (PYTHONHASHSEED); this port keeps `m`'s order.
    """
    reasoning, content = _reasoning_and_content(m)
    psf = dict(m.get("provider_specific_fields") or {})
    for k in m:
        if k not in MESSAGE_FIELDS:
            psf[k] = m[k]
    annotations = m.get("annotations")
    if isinstance(annotations, list):
        other = [a for a in annotations if isinstance(a, dict) and "type" in a and a["type"] != "url_citation"]
        if other:
            psf["annotations"] = other
            annotations = [a for a in annotations if a not in other] or None
    if "thinking_blocks" in m:
        psf["thinking_blocks"] = m["thinking_blocks"]
    out: dict[str, Any] = {}
    if content is not None:
        out["content"] = content
    out["role"] = m.get("role") or "assistant"
    if m.get("tool_calls"):
        out["tool_calls"] = [_tool_call(tc) for tc in m["tool_calls"]]
    if m.get("function_call") is not None:
        fc = m["function_call"]
        out["function_call"] = {"arguments": fc.get("arguments"), "name": fc.get("name")}
    for k in ("audio", "images"):
        if m.get(k) is not None:
            out[k] = m[k]
    if reasoning is not None:
        out["reasoning_content"] = reasoning
    for k in ("thinking_blocks", "reasoning_items"):
        if m.get(k) is not None:
            out[k] = m[k]
    if psf:
        out["provider_specific_fields"] = psf
    if annotations is not None:
        out["annotations"] = annotations
    if m.get("refusal") is not None:
        out["refusal"] = m["refusal"]
    return out


# ---------------------------------------------------------------- the reply: parsed, checked, handed to the engine

@dataclass
class Reply:
    message: dict[str, Any]          # choices[0].message as the provider sent it
    finish_reason: str               # as LiteLLM reports it
    usage: dict[str, Any] | None
    sent: dict[str, Any] = field(default_factory=dict)  # resend(message)


def parse_reply(text: str) -> Reply:
    """An unstreamed Chat Completions answer."""
    p = chat.parse_plain(text)
    m = p.message
    finish = p.finish or p.body["choices"][0].get("finish_details") or "stop"
    if finish == "stop" and m.get("tool_calls"):
        finish = "tool_calls"  # convert_to_model_response_object
    return Reply(m, finish, p.usage, resend(m))


def py312_json_error(text: str) -> str | None:
    """The message of CPython 3.12's json.loads for `text`, or None when it parses (mini-swe-agent runs on the
    Python Harbor installs, 3.12; 3.13 reworded trailing commas)."""
    try:
        json.loads(text)
        return None
    except json.JSONDecodeError as e:
        msg, pos = e.msg, e.pos
        if msg.startswith("Illegal trailing comma before end of "):
            pos += 1
            while pos < len(text) and text[pos] in " \t\n\r":
                pos += 1
            msg = ("Expecting property name enclosed in double quotes" if msg.endswith("object")
                   else "Expecting value")
        line = text.count("\n", 0, pos) + 1
        col = pos - text.rfind("\n", 0, pos)
        return f"{msg}: line {line} column {col} (char {pos})"
    except (TypeError, RecursionError) as e:  # arguments that aren't a string; nesting too deep
        return str(e)


def format_error(reply: Reply) -> tuple[str, bool] | None:
    """mini's parse_toolcall_actions: (error text, has_tool_calls) when the reply is not a valid set of bash calls,
    else None. The error goes into format_error_template; the reply itself is dropped (FormatError)."""
    calls = reply.message.get("tool_calls") or []
    if not calls:
        return "No tool calls found in the response. Every response MUST include at least one tool call.", False
    for tc in calls:
        fn = tc.get("function") or {}
        err, args = "", {}
        raw = fn.get("arguments")
        e = py312_json_error(raw) if isinstance(raw, str) else "the JSON object must be str, bytes or bytearray, not " + type(raw).__name__
        if e is None:
            args = json.loads(raw)
        else:
            err = f"Error parsing tool call arguments: {e}."
        if fn.get("name") != "bash":
            err += f"Unknown tool '{fn.get('name')}'."
        if not isinstance(args, dict) or "command" not in args:
            err += "Missing 'command' argument in bash tool call."
        if err:
            return err.strip(), True
    return None


def to_fausth(reply: Reply) -> dict[str, Any]:
    """The engine's response (spec §14): LiteLLM's text and reasoning, the calls with the provider's ids and raw
    argument text (`as_sent` sends it back as it is), LiteLLM's finish reason. Every reply goes to the engine; the
    post_response hook `format_error` drops the ones mini drops (a call whose arguments aren't JSON is `malformed`,
    with CPython's error as `parse_error`; arguments that aren't text at all are written as JSON there)."""
    m = reply.sent
    out: dict[str, Any] = {"text": m.get("content") or ""}
    if isinstance(m.get("reasoning_content"), str):
        out["reasoning"] = m["reasoning_content"]
    calls = []
    for tc in m.get("tool_calls") or []:
        fn = tc.get("function") or {}
        raw = fn.get("arguments")
        name = fn.get("name")
        call: dict[str, Any] = {"tool": name if isinstance(name, str) else ""}
        error = py312_json_error(raw) if isinstance(raw, str) else "not text"
        if error is None:
            try:
                call["args"], call["raw"] = parse_json(raw), raw
            except ValueError as e:  # JSON CPython reads but Fausth can't hold (NaN, Infinity)
                call["malformed"], call["parse_error"] = raw, str(e)
        else:
            call["malformed"] = raw if isinstance(raw, str) else json.dumps(raw)
            call["parse_error"] = error
        if isinstance(tc.get("id"), str) and tc["id"]:
            call["call_id"] = tc["id"]
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if reply.usage is not None:
        out["usage"] = reply.usage
    out["finish"] = reply.finish_reason
    return out


# ---------------------------------------------------------------- the request body

@dataclass
class WireConfig:
    model: str            # the model id LiteLLM sends: `openai/<id>` minus the provider prefix
    effort: str = ""      # model_kwargs.reasoning_effort ("" = none)


@dataclass
class Notes:
    """What mini-swe-agent's history holds that the engine's request doesn't: each accepted reply as LiteLLM sends it
    back (by its position among the assistant messages). A rejected reply and its format error are the engine's now
    (the post_response hook's `retry`, Fausth 0.7): the request no longer shows the reply, and the error is a user
    message of its own."""
    sent: list[dict[str, Any]] = field(default_factory=list)


class WireMismatch(Exception):
    """The engine's assistant entry and the reply mini-swe-agent would send back disagree (a rebuild bug)."""


def _check_assistant(engine_msg: dict[str, Any], sent: dict[str, Any]) -> None:
    calls = engine_msg.get("tool_calls") or []
    sent_calls = sent.get("tool_calls") or []
    problems = []
    if engine_msg.get("text", "") != (sent.get("content") or ""):
        problems.append("text")
    if engine_msg.get("reasoning") != sent.get("reasoning_content"):
        problems.append("reasoning")
    if [(c.get("call_id"), c["tool"]) for c in calls] != [(t.get("id"), t["function"]["name"]) for t in sent_calls]:
        problems.append("calls")
    elif [_args_text(c) for c in calls] != [t["function"]["arguments"] for t in sent_calls]:
        problems.append("argument text")  # as_sent: the engine's text is LiteLLM's, byte for byte
    if problems:
        raise WireMismatch("assistant message differs from the reply in " + ", ".join(problems))


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes) -> dict[str, Any]:
    """litellm.completion(model, messages, tools=[BASH_TOOL], **model_kwargs) → OpenAIGPTConfig.transform_request →
    the SDK: {"model", "messages", "tools", "reasoning_effort"}. Messages as mini-swe-agent keeps them, `extra`
    removed: system and user `{role, content}` (a format error is a user message of its own, the engine's); the
    reply as `resend` gives it, its calls' argument text the engine's (`as_sent`); tool results `{content,
    tool_call_id, role}` (format_toolcall_observation_messages' order)."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    k = 0  # assistant messages so far

    for m in request["messages"]:
        if m["role"] == "user":
            messages.append({"role": "user", "content": m["text"]})
        elif m["role"] == "assistant":
            if k >= len(notes.sent):
                raise WireMismatch(f"no reply kept for assistant message {k + 1}")
            _check_assistant(m, notes.sent[k])
            sent = dict(notes.sent[k])
            if sent.get("tool_calls"):
                sent["tool_calls"] = [{**t, "function": {**t["function"], "arguments": _args_text(c)}}
                                      for t, c in zip(sent["tool_calls"], m["tool_calls"])]
            messages.append(sent)
            k += 1
        else:
            messages.append({"content": m["text"], "tool_call_id": m["call_id"], "role": "tool"})
    body: dict[str, Any] = {"model": cfg.model, "messages": messages}
    if request["tools"]:
        body["tools"] = chat.tools(request["tools"])
    if cfg.effort:
        body["reasoning_effort"] = cfg.effort
    return body
