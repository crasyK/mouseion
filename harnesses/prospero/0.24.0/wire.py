"""Prospero 0.24.0's wire on an OpenAI-compatible endpoint ([endpoint] kind openai): the request body as
provider.cpp encodechat writes it, and the streamed reply as applychunk/finishpartial read it.

Ported from Prospero 0.24.0 (github.com/skeeto/prospero, tag v0.24.0, src/provider.cpp, src/json.cpp), public
domain (The Unlicense). Research: research/prospero-versions/request-assembly.md.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fausth.render import args_text as _args_text
from fausth.values import parse_json

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import sse  # noqa: E402

import tools  # noqa: E402


@dataclass
class WireConfig:
    model: str
    effort: str = "high"            # [model] effort
    effort_as: str = "reasoning.effort"   # [model] effort_as (the OpenRouter form Prospero's docs give)


def dumps(body: Any) -> str:
    """Prospero's JSON writer (json.cpp printjsonstr): compact, keys in the order written, only `"`, `\\` and
    controls escaped, a lone surrogate as U+FFFD; integers as integers."""
    def fix(v: Any) -> Any:
        if isinstance(v, str):
            return "".join("�" if 0xD800 <= ord(c) <= 0xDFFF else c for c in v)
        if isinstance(v, dict):
            return {fix(k): fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        if isinstance(v, float) and v.is_integer():
            return int(v)
        return v
    return json.dumps(fix(body), ensure_ascii=False, separators=(",", ":"))


def _effort(cfg: WireConfig) -> tuple[str, Any] | None:
    """cfgeffort: where `effort` goes. `reasoning.effort` → {"reasoning": {"effort": …}}; the default is the
    request's own `reasoning_effort`."""
    if not cfg.effort or cfg.effort_as == "none":
        return None
    if cfg.effort_as == "reasoning.effort":
        return "reasoning", {"effort": cfg.effort}
    return "reasoning_effort", cfg.effort


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    """encodechat: model, messages (system, then the history: user, assistant {content, reasoning_content?,
    tool_calls?}, tool {tool_call_id, content}), tools, stream, stream_options; then the effort."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"]}]
    for m in request["messages"]:
        role = m["role"]
        if role == "assistant":
            out: dict[str, Any] = {"role": "assistant", "content": m.get("text", "")}
            if m.get("reasoning"):
                out["reasoning_content"] = m["reasoning"]
            if m.get("tool_calls"):
                out["tool_calls"] = [{"id": c["call_id"], "type": "function",
                                      "function": {"name": c["tool"], "arguments": _args_text(c)}}
                                     for c in m["tool_calls"]]
            messages.append(out)
        elif role == "tool":
            messages.append({"role": "tool", "tool_call_id": m["call_id"], "content": m["text"]})
        else:  # the task and Prospero's nudges and notices: user messages
            messages.append({"role": "user", "content": m["text"]})
    b: dict[str, Any] = {"model": cfg.model, "messages": messages}
    if request["tools"]:
        b["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                        "parameters": t["input"]}} for t in request["tools"]]
    b["stream"] = True
    b["stream_options"] = {"include_usage": True}
    eff = _effort(cfg)
    if eff:
        b[eff[0]] = eff[1]
    return b


# ---------------------------------------------------------------- the reply

@dataclass
class PartCall:
    index: int
    block: int
    id: str = ""
    name: str = ""
    args: str = ""


@dataclass
class Reply:
    think: str = ""
    text: str = ""
    calls: list[PartCall] = field(default_factory=list)
    finish: str | None = None
    usage: dict[str, Any] | None = None
    error: str | None = None
    done: bool = False
    ids: list[str] = field(default_factory=list)   # the committed calls' ids (callid), in order


def _first(delta: dict[str, Any], *names: str) -> str:
    for n in names:
        v = delta.get(n)
        if isinstance(v, str) and v:
            return v
    return ""


def parse(text: str) -> Reply:
    """applychunk over the stream's events: reasoning from the first non-empty of reasoning_content, reasoning,
    reasoning_text (OpenRouter streams `reasoning`; `reasoning_details` is never read), content, the calls by
    index (or position), their ids and names from the first delta that has them (a name repeated whole is kept
    once), the arguments joined; the last finish reason; usage."""
    objs, done = sse.objects(text)
    r = Reply(done=done)
    nblocks = 0
    for j in objs:
        if not isinstance(j, dict):
            continue
        if "error" in j:
            e = j["error"]
            r.error = e if isinstance(e, str) else str((e or {}).get("message") or e)
            continue
        if isinstance(j.get("usage"), dict):
            r.usage = j["usage"]
        choices = j.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        delta = choice.get("delta")
        if not isinstance(delta, dict):
            delta = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        think = _first(delta, "reasoning_content", "reasoning", "reasoning_text")
        if think:
            r.think += think
        content = delta.get("content")
        if isinstance(content, str):
            r.text += content
        for n, c in enumerate(delta.get("tool_calls") or []):
            idx = c.get("index") if isinstance(c.get("index"), int) else n
            pc = next((x for x in r.calls if x.index == idx), None)
            if pc is None:
                pc = PartCall(idx, nblocks)
                nblocks += 1
                r.calls.append(pc)
            fn = c.get("function") or {}
            cid, name, args = c.get("id"), fn.get("name"), fn.get("arguments")
            if isinstance(cid, str) and cid and not pc.id:
                pc.id = cid
            if isinstance(name, str) and name and pc.name != name:
                pc.name += name
            if isinstance(args, str):
                pc.args += args
        fr = choice.get("finish_reason")
        if isinstance(fr, str) and fr:
            r.finish = fr
    r.calls.sort(key=lambda c: c.block)
    return r


def visible(r: Reply) -> bool:
    return bool(r.text.strip(tools.WS))


def to_fausth(r: Reply, ids: list[str]) -> dict[str, Any]:
    """The engine's response (spec §14): the text, the reasoning, the calls under Prospero's ids with the model's
    argument text as `raw` (a text that isn't JSON is `malformed`)."""
    out: dict[str, Any] = {"text": r.text}
    if r.think:
        out["reasoning"] = r.think
    calls = []
    for c, cid in zip(r.calls, ids):
        call: dict[str, Any] = {"tool": c.name, "call_id": cid}
        try:
            call["args"], call["raw"] = parse_json(c.args), c.args
        except ValueError as e:
            call["malformed"], call["parse_error"] = c.args, str(e)
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if r.finish:
        out["finish"] = r.finish
    if r.usage is not None:
        out["usage"] = r.usage
    return out
