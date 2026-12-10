"""R&D-Agent 1.0.0's wire: what its LiteLLMAPIBackend sends through LiteLLM 1.102.1 for `openai/<model>` with
OPENAI_API_BASE (the OpenAI Python SDK 2.54.0's sync client), streamed (research/rd-agent-versions/request-assembly.md).

Chat: `completion(messages=..., stream=True, max_retries=0, model, temperature, max_tokens, reasoning_effort)`. The
body, in the order LiteLLM's OpenAI handler builds it: messages (role and content, nothing else), model (the
`openai/` prefix dropped), reasoning_effort, stream, temperature; max_tokens is None (chat_max_tokens unset) and left
out; no response_format: R&D-Agent asks for {"type": "json_object"} but drops it because LiteLLM's model map doesn't
say the model supports a response schema (the request then carries none: NOTES.md). Compact JSON, raw UTF-8.

Embeddings: `embedding(model="openai/<model>", input=[...])`: {"model": ..., "input": [...]}.

Resends: LiteLLM passes max_retries=0 for chat, so the SDK sends each chat request once
(`x-stainless-retry-count: 0`); R&D-Agent's own loop (_try_create_chat_completion_or_embedding, 10 tries) sends the
same messages again after any failure (run.py). Embedding requests go through LiteLLM's default client: the SDK's
resends (max_retries 2) are counted, not rebuilt past the recorded ones.

Ported from R&D-Agent / LiteLLM / the OpenAI Python SDK (MIT, MIT, Apache-2.0).
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "lib" / "py" / "mouseion_lib").is_dir()) / "lib" / "py"))
from mouseion_lib import sse  # noqa: E402

# litellm/litellm_core_utils/core_helpers.py map_finish_reason, for the values an OpenAI-compatible stream sends
FINISH = {"stop": "stop", "eos": "stop", "stop_sequence": "stop", "end_turn": "stop", "length": "length",
          "max_tokens": "length", "content_filter": "content_filter", "tool_calls": "tool_calls",
          "function_call": "function_call"}


@dataclass
class WireConfig:
    model: str                 # without the `openai/` prefix
    temperature: float
    reasoning_effort: str | None
    embedding_model: str       # without the `openai/` prefix


def body(request: dict[str, Any], cfg: WireConfig) -> dict[str, Any]:
    """The engine's request (system + user/assistant messages, as the hook `prompt` replaced the context; the file's
    `request` parameters, §9.5) as the body LiteLLM sends."""
    messages = []
    if request.get("system") is not None:
        messages.append({"role": "system", "content": request["system"]})
    for m in request["messages"]:
        if m["role"] not in ("user", "assistant") or m.get("parts") or m.get("tool_calls"):
            raise ValueError(f"R&D-Agent sends system, user and assistant messages with plain text, not {m!r}")
        messages.append({"role": m["role"], "content": m["text"]})
    params = request.get("params") or {}
    b: dict[str, Any] = {"messages": messages, "model": cfg.model}
    if params.get("reasoning_effort") is not None:
        b["reasoning_effort"] = params["reasoning_effort"]
    b["stream"] = True
    if params.get("temperature") is not None:
        b["temperature"] = params["temperature"]
    return b


def embedding_body(inputs: list[str], cfg: WireConfig) -> dict[str, Any]:
    return {"model": cfg.embedding_model, "input": list(inputs)}


def dumps(b: Any) -> str:
    return json.dumps(b, ensure_ascii=False, separators=(",", ":"))


def outcome(e: dict[str, Any]) -> tuple[str, str]:
    """('ok' | 'error', why) for one recorded chat answer: LiteLLM raises for anything but a 200 stream that ends
    (R&D-Agent's loop then sends it again)."""
    status = int(e.get("status") or 0)
    if status == 0 or e.get("error") or e.get("client_disconnected"):
        return "error", f"no answer ({e.get('error') or 'disconnected'})"
    if status != 200:
        return "error", f"HTTP {status}"
    objs, done = sse.objects(e.get("resp_text") or "")
    if any("error" in o for o in objs):
        return "error", "an error event in the stream"
    if not done and not any((o.get("choices") or [{}])[0].get("finish_reason") for o in objs if o.get("choices")):
        return "error", "a stream that ends without a finish"
    return "ok", ""


def stream_reply(e: dict[str, Any]) -> tuple[str, str | None, str]:
    """(content, finish_reason, reasoning) as LiteLLMAPIBackend reads the stream: content is the concatenation of
    each chunk's `delta.content` (None as ""), finish_reason the last one a chunk carries (LiteLLM's mapping)."""
    objs, _ = sse.objects(e.get("resp_text") or "")
    content, finish, reasoning = "", None, ""
    for o in objs:
        ch = o.get("choices") or []
        if not ch:
            continue
        c = ch[0]
        if c.get("finish_reason"):
            finish = FINISH.get(c["finish_reason"], c["finish_reason"])
        d = c.get("delta") or {}
        if "content" in d:
            content += d["content"] or ""
        if isinstance(d.get("reasoning"), str):
            reasoning += d["reasoning"]
    return content, finish, reasoning


def embedding_outcome(e: dict[str, Any], n: int) -> tuple[str, str]:
    status = int(e.get("status") or 0)
    if status == 0 or e.get("error"):
        return "resend", f"no answer ({e.get('error') or 'disconnected'})"
    if status in (408, 409, 429) or status >= 500:
        return "resend", f"HTTP {status}"
    if status != 200:
        return "error", f"HTTP {status}"
    try:
        data = json.loads(e["resp_text"])["data"]
        assert len(data) == n
    except (ValueError, KeyError, TypeError, AssertionError):
        return "error", "an answer that isn't the embeddings asked for"
    return "ok", ""


def embeddings(e: dict[str, Any]) -> list[list[float]]:
    """`[data["embedding"] for data in response.data]` (LiteLLM keeps the server's order)."""
    return [d["embedding"] for d in json.loads(e["resp_text"])["data"]]


def headers(e: dict[str, Any]) -> dict[str, str]:
    h = e.get("req_headers") or {}
    return {str(k).lower(): v for k, v in (h.items() if isinstance(h, dict) else h)}
