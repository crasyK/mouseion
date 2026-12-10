#!/usr/bin/env python3
"""Mouseion's recording proxy: an OpenAI-compatible pass-through that keeps every request and reply byte for byte,
and translates the two API formats KIT doesn't serve.

A harness talks to it as its model endpoint. The proxy checks the client's key, swaps in the upstream key, forwards
the request body unchanged, streams the answer back as it arrives, and appends one JSON line per call to
`<out>/<recording id>.jsonl`. The recording id comes from the path: a base URL of `http://<host>:<port>/r/<id>/v1`
records into `<id>.jsonl`; a plain `/v1` records into `default.jsonl`; anything else at the proxy's root (Grok
Build's `GET /`, Muse Code's `GET /muse-code/models`) into `_root.jsonl`, answered by the proxy itself.

Two formats are translated to Chat Completions and back (plan-automation.md §3 step 7), since KIT answers them 405:
- OpenAI Responses, `POST …/v1/responses` (Codex, Muse Code, Trae Agent);
- Gemini generateContent, `POST …[/v1]/v1beta/models/<model>:streamGenerateContent?alt=sse` and `:generateContent`
  (Gemini CLI, Antigravity CLI).
Such an entry keeps the harness's own bytes in `req_text`/`resp_text` and KIT's side in `upstream_req_text`/
`upstream_resp_text`, marked `translated: "responses"|"gemini"`.

Stdlib only. Bodies are stored as text when they are valid UTF-8 (`*_text`), else as base64 (`*_b64`). The key, in
whichever header (Authorization, x-api-key, x-goog-api-key, api-key) or `?key=` it comes, is never recorded or
forwarded. A request whose answer never arrives is still written: when the client goes away, or when the proxy is
stopped (SIGTERM/SIGINT).

    python3 recorder.py --listen 127.0.0.1:8788 --listen 192.0.2.1:8788 \\
        --upstream https://ki-toolbox.scc.kit.edu/api/v1 --upstream-key-env KIT_AI_API_KEY \\
        --env-file $UPSTREAM_ENV_FILE --key-file $MOUSEION_SECRETS/mouseion-proxy-key.txt \\
        --out ~/research/mouseion/recordings
"""
from __future__ import annotations

import argparse
import base64
import hmac
import http.client
import json
import os
import re
import select
import signal
import socket
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

USER_AGENT = "mouseion-recorder/0.3"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")  # a leading "_" is reserved for the proxy's own logs
ROOT_LOG = "_root"  # requests outside /r/<id>/ and /v1/: never forwarded, answered here, logged in _root.jsonl
# Headers a client may carry its key in (OpenAI-style Bearer, Anthropic's x-api-key, Google's x-goog-api-key, Azure's
# api-key): any of them is accepted as the client key, and none is ever recorded or forwarded.
KEY_HEADERS = ("authorization", "x-api-key", "x-goog-api-key", "api-key")
KEY_QUERY = re.compile(r"([?&])key=[^&]*")  # Google's ?key=: accepted, removed from what is recorded and forwarded

HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
              "transfer-encoding", "upgrade", "content-length", "content-encoding"}

MUSE_CATALOG = "/muse-code/models"  # Muse Code asks this at the base URL's origin and won't start without a catalog
RESPONSES_PATH = "/v1/responses"
GEMINI_RE = re.compile(r"^(?:/v1)?/(v1beta|v1alpha|v1)/models/([^/:?]+):(streamGenerateContent|generateContent)$")
# KIT (LiteLLM → vLLM) words an over-long prompt in its own way; this maps it to the code each API's clients act on.
# Opt-in overflow answer (decision 26 (1)): a base URL of `/r/<id>/_overflow/<N>/v1` makes the proxy answer a Chat
# Completions request whose prompt estimate passes N tokens with a provider-style 400 `context_length_exceeded`, itself,
# without forwarding it (Junie and Prime compact only after such an error). The segment is removed before anything
# else: every other request of that recording is forwarded and recorded exactly as without it.
OVERFLOW_SEG = re.compile(r"^/_overflow/([1-9][0-9]{0,8})(?=/|$)")
OVERFLOW_PATH = "/v1/chat/completions"


def prompt_estimate(body: bytes) -> int:
    """The overflow mode's prompt size: ceil(UTF-8 bytes of the whole request body / 4). Crude on purpose: it is
    computable from `req_text` alone, so a replay can tell which requests the proxy refused and why."""
    return (len(body) + 3) // 4


def overflow_body(limit: int, estimate: int) -> bytes:
    """OpenAI's own wording and shape for an over-long prompt (what Junie's and Prime's detectors match)."""
    return jdump({"error": {
        "message": f"This model's maximum context length is {limit} tokens. However, your messages resulted in "
                   f"{estimate} tokens. Please reduce the length of the messages.",
        "type": "invalid_request_error", "param": "messages", "code": "context_length_exceeded"}}).encode()


OVERFLOW_RE = re.compile(r"context[ _-]?(length|window)|maximum context|prompt is too long|too many tokens|"
                         r"input (is )?too long|exceeds? (the )?(model'?s? )?(max(imum)? )?context", re.I)


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def body_fields(prefix: str, data: bytes) -> dict:
    try:
        return {f"{prefix}_text": data.decode("utf-8")}
    except UnicodeDecodeError:
        return {f"{prefix}_b64": base64.b64encode(data).decode("ascii")}


def read_env_file(path: Path, name: str) -> str | None:
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith(f"{name}="):
            value = line.split("=", 1)[1].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value
    return None


def new_id() -> str:
    return uuid.uuid4().hex


# ===================================================================================================================
# KIT's Chat Completions stream, parsed into neutral deltas
# ===================================================================================================================

class ChatStream:
    """Reads KIT's Chat Completions SSE bytes and yields deltas for the writers:
    ("reasoning", text), ("content", text), ("tool", index, id|None, name|None, argument piece).
    Keeps `finish` (the last finish_reason), `usage`, `done` ([DONE] seen) and `error` (an error object in the stream).
    """

    def __init__(self):
        self.buf = b""
        self.finish: str | None = None
        self.usage: dict | None = None
        self.done = False
        self.error = None
        self.id: str | None = None

    def feed(self, data: bytes) -> list:
        self.buf += data
        out = []
        while True:
            m = re.search(rb"\r?\n\r?\n", self.buf)
            if not m:
                return out
            block, self.buf = self.buf[:m.start()], self.buf[m.end():]
            out += self._block(block)

    def close(self) -> list:
        block, self.buf = self.buf, b""
        return self._block(block) if block.strip() else []

    def _block(self, block: bytes) -> list:
        # SSE lines end only at \r\n, \n or \r (str.splitlines would also split at U+2028/2029/0085 inside JSON)
        lines = re.split(r"\r\n|\n|\r", block.decode("utf-8", "replace"))
        data = "\n".join(l[5:].lstrip(" ") for l in lines if l.startswith("data:"))
        if not data:
            return []
        if data.strip() == "[DONE]":
            self.done = True
            return []
        try:
            obj = json.loads(data)
        except ValueError:
            return []
        if not isinstance(obj, dict):
            return []
        if obj.get("error") is not None and not obj.get("choices"):
            self.error = obj["error"]
            return []
        self.id = self.id or obj.get("id")
        if obj.get("usage"):
            self.usage = obj["usage"]
        evs: list = []
        for ch in obj.get("choices") or []:
            if ch.get("index", 0) != 0:
                continue
            d = ch.get("delta") or ch.get("message") or {}
            r = d["reasoning_content"] if "reasoning_content" in d else d.get("reasoning")
            if r:
                evs.append(("reasoning", r))
            if d.get("content"):
                evs.append(("content", d["content"]))
            for tc in d.get("tool_calls") or []:
                fn = tc.get("function") or {}
                evs.append(("tool", tc.get("index", 0), tc.get("id"), fn.get("name"), fn.get("arguments") or ""))
            if ch.get("finish_reason"):
                self.finish = ch["finish_reason"]
        return evs

    @property
    def complete(self) -> bool:
        """KIT ended its answer properly (a finish reason, or [DONE])."""
        return self.error is None and (self.finish is not None or self.done)


def upstream_error_message(data: bytes) -> tuple[str, str | None, str | None]:
    """(message, type, code) from KIT's error body: LiteLLM's {"error": {...}} or FastAPI's {"detail": ...}."""
    text = data.decode("utf-8", "replace")
    try:
        obj = json.loads(text)
    except ValueError:
        return text.strip() or "upstream error", None, None
    if isinstance(obj, dict):
        err = obj.get("error")
        if isinstance(err, dict):
            code = err.get("code")
            return str(err.get("message") or text), err.get("type"), (str(code) if code is not None else None)
        if isinstance(err, str):
            return err, None, None
        if "detail" in obj:
            d = obj["detail"]
            return d if isinstance(d, str) else jdump(d), None, None
    return text, None, None


# ===================================================================================================================
# OpenAI Responses ↔ Chat Completions
# ===================================================================================================================

def _text_of_parts(content) -> str:
    if isinstance(content, str):
        return content
    out = []
    for p in content or []:
        if isinstance(p, str):
            out.append(p)
        elif isinstance(p, dict) and isinstance(p.get("text"), str):
            out.append(p["text"])
    return "".join(out)


def _chat_content(content, notes: list):
    """A Responses message content (string or parts) as Chat Completions content: a string, or a list of parts when
    there is more than one part or an image."""
    if isinstance(content, str):
        return content
    parts = []
    for p in content or []:
        t = p.get("type") if isinstance(p, dict) else None
        if t in ("input_text", "output_text", "text", "summary_text", "reasoning_text"):
            parts.append({"type": "text", "text": p.get("text", "")})
        elif t == "refusal":
            parts.append({"type": "text", "text": p.get("refusal", "")})
        elif t == "input_image":
            url = p.get("image_url") or (f"file:{p['file_id']}" if p.get("file_id") else "")
            img = {"url": url}
            if p.get("detail"):
                img["detail"] = p["detail"]
            parts.append({"type": "image_url", "image_url": img})
        else:
            notes.append(f"content part of type {t!r} dropped")
    if len(parts) == 1 and parts[0]["type"] == "text":
        return parts[0]["text"]
    return parts


def responses_to_chat(req: dict) -> tuple[dict, dict, list]:
    """A Responses request as a Chat Completions request for KIT. Returns (chat body, context for the answer, notes).

    Choices (recorded with every entry as `translation_notes` where something was dropped):
    - `instructions` → a first `system` message; every input message keeps its role (`developer` included: KIT renders
      it as it renders `system`, checked 2026-11-26).
    - Consecutive `reasoning`, assistant `message` and `function_call` items form one assistant message: reasoning
      text (`content[].reasoning_text`, else the summary) → `reasoning_content` (the harness chose to send it back, so
      KIT sees it), message text → `content`, calls → `tool_calls` with `arguments` unchanged and `call_id` as the id.
      `encrypted_content`, item ids, `phase` and `status` are dropped.
    - `function_call_output` → a `tool` message.
    - Tools in a `namespace` are flattened to `<namespace>.<name>` (Muse's 33 `muse.*`; KIT accepts dots); a
      `function_call` with a `namespace` goes back under that joined name. Hosted tools (`web_search`, …) are dropped.
    - `reasoning.effort` → `reasoning_effort` (value unchanged), `max_output_tokens` → `max_tokens`, `text.format` →
      `response_format`. Dropped: `store`, `include`, `prompt_cache_key`, `client_metadata`, `metadata`,
      `reasoning.summary`, `service_tier`, `truncation`, `user`, `safety_identifier`, `text.verbosity`.
    - KIT is always asked to stream (with usage), whatever the client asked; a non-streamed client gets one JSON body.
    """
    notes: list = []
    msgs: list = []
    instr = req.get("instructions")
    if isinstance(instr, str) and instr:
        msgs.append({"role": "system", "content": instr})
    inp = req.get("input")
    items = [{"type": "message", "role": "user", "content": inp}] if isinstance(inp, str) else list(inp or [])
    if isinstance(instr, list):
        items = instr + items
    cur: dict | None = None

    def flush():
        nonlocal cur
        if cur is None:
            return
        m: dict = {"role": "assistant"}
        text = "".join(cur["content"])
        m["content"] = text if (text or not cur["tool_calls"]) else None
        reasoning = "".join(cur["reasoning"])
        if reasoning:
            m["reasoning_content"] = reasoning
        if cur["tool_calls"]:
            m["tool_calls"] = cur["tool_calls"]
        msgs.append(m)
        cur = None

    def assistant() -> dict:
        nonlocal cur
        if cur is None:
            cur = {"content": [], "reasoning": [], "tool_calls": []}
        return cur

    for it in items:
        if not isinstance(it, dict):
            notes.append("non-object input item dropped")
            continue
        t = it.get("type") or ("message" if "role" in it else None)
        if t == "message":
            role = it.get("role", "user")
            if role == "assistant":
                assistant()["content"].append(_text_of_parts(it.get("content")))
            else:
                flush()
                msgs.append({"role": role, "content": _chat_content(it.get("content"), notes)})
        elif t == "reasoning":
            parts = it.get("content") or it.get("summary") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            if not it.get("content") and it.get("summary"):
                text = "\n\n".join(p.get("text", "") for p in parts if isinstance(p, dict))
            assistant()["reasoning"].append(text)
        elif t == "function_call":
            name = it.get("name", "")
            if it.get("namespace"):
                name = f"{it['namespace']}.{name}"
            assistant()["tool_calls"].append({"id": it.get("call_id") or it.get("id") or "",
                                              "type": "function",
                                              "function": {"name": name, "arguments": it.get("arguments", "")}})
        elif t == "function_call_output":
            flush()
            out = it.get("output", "")
            if not isinstance(out, str):
                if isinstance(out, list) and any(isinstance(p, dict) and p.get("type") != "input_text" for p in out):
                    notes.append("non-text tool output parts dropped")
                out = _text_of_parts(out)
            msgs.append({"role": "tool", "tool_call_id": it.get("call_id", ""), "content": out})
        else:
            notes.append(f"input item of type {t!r} dropped")
    flush()

    tools: list = []
    names: dict = {}  # joined name → (namespace, name) for the answer
    for tl in req.get("tools") or []:
        tt = tl.get("type")
        if tt == "function":
            tools.append(_chat_tool(tl["name"], tl))
        elif tt == "namespace":
            ns = tl.get("name", "")
            for sub in tl.get("tools") or []:
                if sub.get("type", "function") == "function":
                    joined = f"{ns}.{sub['name']}"
                    names[joined] = (ns, sub["name"])
                    tools.append(_chat_tool(joined, sub))
                else:
                    notes.append(f"tool of type {sub.get('type')!r} in namespace {ns!r} dropped")
        else:
            notes.append(f"tool of type {tt!r} dropped")

    chat: dict = {"model": req.get("model"), "messages": msgs}
    if tools:
        chat["tools"] = tools
        tc = req.get("tool_choice")
        if isinstance(tc, str):
            chat["tool_choice"] = tc
        elif isinstance(tc, dict) and tc.get("type") == "function" and tc.get("name"):
            chat["tool_choice"] = {"type": "function", "function": {"name": tc["name"]}}
        elif tc is not None:
            notes.append(f"tool_choice {jdump(tc)[:80]} sent as auto")
            chat["tool_choice"] = "auto"
        if "parallel_tool_calls" in req:
            chat["parallel_tool_calls"] = req["parallel_tool_calls"]
    reasoning = req.get("reasoning") or {}
    if reasoning.get("effort"):
        chat["reasoning_effort"] = reasoning["effort"]
    if req.get("max_output_tokens") is not None:
        chat["max_tokens"] = req["max_output_tokens"]
    for k in ("temperature", "top_p"):
        if req.get(k) is not None:
            chat[k] = req[k]
    fmt = (req.get("text") or {}).get("format") or {}
    if fmt.get("type") == "json_schema":
        js = {"name": fmt.get("name", "response"), "schema": fmt.get("schema", {})}
        if "strict" in fmt:
            js["strict"] = fmt["strict"]
        chat["response_format"] = {"type": "json_schema", "json_schema": js}
    elif fmt.get("type") == "json_object":
        chat["response_format"] = {"type": "json_object"}
    for k in ("previous_response_id", "conversation", "background"):
        if req.get(k):
            notes.append(f"{k} not supported, dropped")
    chat["stream"] = True
    chat["stream_options"] = {"include_usage": True}
    ctx = {"stream": bool(req.get("stream")), "model": req.get("model"), "names": names}
    return chat, ctx, notes


def _chat_tool(name: str, t: dict) -> dict:
    fn: dict = {"name": name}
    if t.get("description") is not None:
        fn["description"] = t["description"]
    if t.get("parameters") is not None:
        fn["parameters"] = t["parameters"]
    if "strict" in t:
        fn["strict"] = t["strict"]
    return {"type": "function", "function": fn}


def responses_usage(u: dict | None) -> dict | None:
    if not u:
        return None
    pt, ct = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
    return {"input_tokens": pt,
            "input_tokens_details": {"cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0},
            "output_tokens": ct,
            "output_tokens_details": {"reasoning_tokens":
                                      (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0},
            "total_tokens": u.get("total_tokens") or pt + ct}


class ResponsesWriter:
    """Builds the Responses answer from KIT's deltas: SSE events as they come (every one with `sequence_number`), or
    one JSON body. Items are contiguous: reasoning, message and each call open when their first delta arrives and are
    done when another kind starts (KIT's order: reasoning, text, calls). Ids: `resp_<hex>`, `rs_/msg_/fc_<hex>_<n>`
    (prefixed, which Codex requires to send them back); `call_id` is KIT's tool call id."""

    def __init__(self, ctx: dict, rid: str | None = None, created_at: int | None = None):
        self.ctx = ctx
        self.hex = rid or new_id()
        self.rid = f"resp_{self.hex}"
        self.created_at = created_at if created_at is not None else int(time.time())
        self.seq = 0
        self.items: list[dict] = []  # done items, in output order
        self.open: dict | None = None  # {"kind", "item", "index", "parts", "tool_index"}
        self.n = 0
        self.notes: list = []
        self.closed_tools: set = set()

    # -- events
    def _ev(self, typ: str, **fields) -> bytes:
        obj = {"type": typ, "sequence_number": self.seq, **fields}
        self.seq += 1
        return f"event: {typ}\ndata: {jdump(obj)}\n\n".encode()

    def _response(self, status: str, output: list, usage, incomplete=None, error=None) -> dict:
        return {"id": self.rid, "object": "response", "created_at": self.created_at, "status": status,
                "error": error, "incomplete_details": incomplete, "model": self.ctx.get("model"),
                "output": output, "usage": usage}

    def start(self) -> bytes:
        pre = self._response("in_progress", [], None)
        return self._ev("response.created", response=pre) + self._ev("response.in_progress", response=pre)

    def _next_id(self, prefix: str) -> str:
        i = f"{prefix}_{self.hex}_{self.n}"
        self.n += 1
        return i

    def _close(self) -> bytes:
        o, self.open = self.open, None
        if o is None:
            return b""
        out = b""
        it, k = o["item"], o["index"]
        text = "".join(o["parts"])
        if o["kind"] == "reasoning":
            it["content"] = [{"type": "reasoning_text", "text": text}]
            out += self._ev("response.reasoning_text.done", item_id=it["id"], output_index=k, content_index=0,
                            text=text)
        elif o["kind"] == "message":
            part = {"type": "output_text", "annotations": [], "text": text}
            it["status"] = "completed"
            it["content"] = [part]
            out += self._ev("response.output_text.done", item_id=it["id"], output_index=k, content_index=0, text=text)
            out += self._ev("response.content_part.done", item_id=it["id"], output_index=k, content_index=0,
                            part=part)
        else:
            it["status"] = "completed"
            it["arguments"] = text
            self.closed_tools.add(o["tool_index"])
            out += self._ev("response.function_call_arguments.done", item_id=it["id"], output_index=k,
                            arguments=text)
        self.items.append(it)
        return out + self._ev("response.output_item.done", output_index=k, item=it)

    def _open(self, kind: str, item: dict, tool_index=None) -> bytes:
        k = len(self.items)
        self.open = {"kind": kind, "item": item, "index": k, "parts": [], "tool_index": tool_index}
        out = self._ev("response.output_item.added", output_index=k, item=dict(item))
        if kind == "message":
            out += self._ev("response.content_part.added", item_id=item["id"], output_index=k, content_index=0,
                            part={"type": "output_text", "annotations": [], "text": ""})
        return out

    def feed(self, evs: list) -> bytes:
        out = b""
        for ev in evs:
            if ev[0] == "reasoning":
                if not self.open or self.open["kind"] != "reasoning":
                    out += self._close()
                    out += self._open("reasoning", {"id": self._next_id("rs"), "type": "reasoning", "summary": [],
                                                    "content": []})
                o = self.open
                o["parts"].append(ev[1])
                out += self._ev("response.reasoning_text.delta", item_id=o["item"]["id"], output_index=o["index"],
                                content_index=0, delta=ev[1])
            elif ev[0] == "content":
                if not self.open or self.open["kind"] != "message":
                    out += self._close()
                    out += self._open("message", {"id": self._next_id("msg"), "type": "message",
                                                  "status": "in_progress", "content": [], "role": "assistant"})
                o = self.open
                o["parts"].append(ev[1])
                out += self._ev("response.output_text.delta", item_id=o["item"]["id"], output_index=o["index"],
                                content_index=0, delta=ev[1])
            else:
                _, idx, cid, name, args = ev
                if not self.open or self.open["kind"] != "call" or self.open["tool_index"] != idx:
                    if idx in self.closed_tools:
                        self.notes.append(f"late argument piece for tool call {idx} dropped")
                        continue
                    out += self._close()
                    full = name or ""
                    item = {"id": self._next_id("fc"), "type": "function_call", "status": "in_progress",
                            "arguments": "", "call_id": cid or f"call_{self.hex}_{idx}", "name": full}
                    if full in self.ctx.get("names", {}):
                        ns, short = self.ctx["names"][full]
                        item["name"], item["namespace"] = short, ns
                    out += self._open("call", item, idx)
                o = self.open
                if name and not o["item"]["name"]:
                    o["item"]["name"] = name
                if args:
                    o["parts"].append(args)
                    out += self._ev("response.function_call_arguments.delta", item_id=o["item"]["id"],
                                    output_index=o["index"], delta=args)
        return out

    def _final(self, finish: str | None, usage: dict | None) -> tuple[str, dict]:
        incomplete = None
        status = "completed"
        if finish == "length":
            status, incomplete = "incomplete", {"reason": "max_output_tokens"}
        elif finish == "content_filter":
            status, incomplete = "incomplete", {"reason": "content_filter"}
        return status, self._response(status, list(self.items), responses_usage(usage), incomplete)

    def finish(self, finish: str | None, usage: dict | None) -> bytes:
        out = self._close()
        status, resp = self._final(finish, usage)
        return out + self._ev("response.completed" if status == "completed" else "response.incomplete",
                              response=resp)

    def fail(self, message: str, code: str | None = None) -> bytes:
        out = self._close()
        resp = self._response("failed", list(self.items), None,
                              error={"code": code or "server_error", "message": message})
        return out + self._ev("response.failed", response=resp)

    def final_response(self, finish: str | None, usage: dict | None) -> dict:
        self._close()
        return self._final(finish, usage)[1]


def responses_error(status: int, data: bytes) -> bytes:
    msg, typ, code = upstream_error_message(data)
    if status == 400 and OVERFLOW_RE.search(msg):
        code = "context_length_exceeded"
    return jdump({"error": {"message": msg, "type": typ or ("invalid_request_error" if status < 500 else
                                                             "server_error"),
                            "param": None, "code": code}}).encode()


# ===================================================================================================================
# Gemini generateContent ↔ Chat Completions
# ===================================================================================================================

LEVELS = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low", "MINIMAL": "minimal"}
FINISH = {"stop": "STOP", "tool_calls": "STOP", "function_call": "STOP", "length": "MAX_TOKENS",
          "content_filter": "SAFETY"}
GSTATUS = {400: "INVALID_ARGUMENT", 401: "UNAUTHENTICATED", 403: "PERMISSION_DENIED", 404: "NOT_FOUND",
           405: "UNIMPLEMENTED", 409: "ABORTED", 413: "INVALID_ARGUMENT", 422: "INVALID_ARGUMENT",
           429: "RESOURCE_EXHAUSTED", 499: "CANCELLED", 500: "INTERNAL", 501: "UNIMPLEMENTED", 502: "UNAVAILABLE",
           503: "UNAVAILABLE", 504: "DEADLINE_EXCEEDED"}


def _lower_types(schema):
    """Gemini's OpenAPI-style `parameters` (types in capitals) as JSON Schema."""
    if isinstance(schema, dict):
        return {k: (v.lower() if k == "type" and isinstance(v, str) else _lower_types(v)) for k, v in schema.items()}
    if isinstance(schema, list):
        return [_lower_types(v) for v in schema]
    return schema


def gemini_to_chat(req: dict, model: str, stream: bool) -> tuple[dict, dict, list]:
    """A generateContent request as a Chat Completions request for KIT. Returns (chat body, context, notes).

    Choices:
    - `systemInstruction` → one `system` message (parts' text joined with "\n").
    - A content's `functionResponse` parts → one `tool` message each, whatever the content's role (Antigravity sends
      them as role `model`), before the content's text; `tool_call_id` = the response's `id` (else the oldest
      unanswered call of that name); `content` = `response.output` when that is all there is, else the JSON of
      `response` (so `{"error": …}` stays visible).
    - Model text parts → assistant `content`; `thought` parts → `reasoning_content`; `functionCall` parts →
      `tool_calls` with `arguments` = `args` as JSON in KIT's own spacing (", ", ": ") and key order kept;
      `thoughtSignature` dropped.
    - User text parts → `user` content (a string for one part, a list of text parts for several); `inlineData` images
      → `image_url` data URLs; other media dropped.
    - `functionDeclarations` → function tools (`parametersJsonSchema` as is, OpenAPI `parameters` with types
      lower-cased); other tools (Google Search, code execution) dropped. `toolConfig` → `tool_choice`.
    - `thinkingConfig.thinkingLevel` → `reasoning_effort` (lower-case); a `thinkingBudget` is not sent;
      `includeThoughts` decides whether reasoning comes back as thought parts. `maxOutputTokens` → `max_tokens`,
      `temperature`, `topP`, `stopSequences`, penalties, `seed`; `responseMimeType` JSON → `response_format`;
      `topK`, `candidateCount`, `safetySettings` dropped.
    - The model name in the path goes to KIT unchanged (side calls naming Gemini models fail there, as shipped).
    """
    notes: list = []
    msgs: list = []
    si = req.get("systemInstruction") or req.get("system_instruction")
    if isinstance(si, str):
        msgs.append({"role": "system", "content": si})
    elif isinstance(si, dict):
        msgs.append({"role": "system", "content": "\n".join(p.get("text", "") for p in si.get("parts") or []
                                                            if isinstance(p, dict) and "text" in p)})
    pending: dict[str, list] = {}  # name → unanswered call ids, oldest first
    for ci, c in enumerate(req.get("contents") or []):
        role = c.get("role") or "user"
        parts = c.get("parts") or []
        calls, resps, texts, thoughts, media = [], [], [], [], []
        for p in parts:
            if "functionCall" in p:
                calls.append(p["functionCall"])
            elif "functionResponse" in p:
                resps.append(p["functionResponse"])
            elif "text" in p:
                (thoughts if p.get("thought") else texts).append(p["text"])
            elif "inlineData" in p or "fileData" in p:
                media.append(p)
            else:
                notes.append(f"part with keys {sorted(p)} dropped")
        if role == "model":
            if media:
                notes.append("media in a model turn dropped")
            if calls or texts or thoughts:
                m: dict = {"role": "assistant"}
                text = "".join(texts)
                m["content"] = text if (text or not calls) else None
                if thoughts:
                    m["reasoning_content"] = "".join(thoughts)
                if calls:
                    tcs = []
                    for pi, fc in enumerate(calls):
                        cid = fc.get("id") or f"call_{ci}_{pi}"
                        pending.setdefault(fc.get("name", ""), []).append(cid)
                        tcs.append({"id": cid, "type": "function",
                                    "function": {"name": fc.get("name", ""),
                                                 "arguments": json.dumps(fc.get("args") or {}, ensure_ascii=False)}})
                    m["tool_calls"] = tcs
                msgs.append(m)
            msgs += _tool_messages(resps, pending, ci)
        else:
            msgs += _tool_messages(resps, pending, ci)
            if thoughts:
                notes.append("thought parts in a user turn dropped")
            if texts or media:
                cparts = [{"type": "text", "text": t} for t in texts]
                for p in media:
                    d = p.get("inlineData")
                    if d and str(d.get("mimeType", "")).startswith("image/"):
                        cparts.append({"type": "image_url",
                                       "image_url": {"url": f"data:{d['mimeType']};base64,{d.get('data', '')}"}})
                    else:
                        notes.append("non-image media part dropped")
                if cparts:
                    msgs.append({"role": "user", "content": cparts[0]["text"] if len(cparts) == 1 and
                                 cparts[0]["type"] == "text" else cparts})

    tools: list = []
    for tl in req.get("tools") or []:
        decls = tl.get("functionDeclarations") or tl.get("function_declarations")
        if decls is None:
            notes.append(f"tool {sorted(tl)} dropped")
            continue
        for d in decls:
            fn: dict = {"name": d.get("name", "")}
            if d.get("description") is not None:
                fn["description"] = d["description"]
            if d.get("parametersJsonSchema") is not None:
                fn["parameters"] = d["parametersJsonSchema"]
            elif d.get("parameters") is not None:
                fn["parameters"] = _lower_types(d["parameters"])
            else:
                fn["parameters"] = {"type": "object", "properties": {}}
            tools.append({"type": "function", "function": fn})

    chat: dict = {"model": model, "messages": msgs}
    if tools:
        chat["tools"] = tools
        fcc = (req.get("toolConfig") or {}).get("functionCallingConfig") or {}
        mode = str(fcc.get("mode", "")).upper()
        allowed = fcc.get("allowedFunctionNames") or []
        if mode == "NONE":
            chat["tool_choice"] = "none"
        elif mode == "ANY":
            chat["tool_choice"] = ({"type": "function", "function": {"name": allowed[0]}} if len(allowed) == 1
                                   else "required")
        elif mode and mode != "AUTO":
            notes.append(f"functionCallingConfig mode {mode} sent as auto")
    gc = req.get("generationConfig") or {}
    tc = gc.get("thinkingConfig") or {}
    level = tc.get("thinkingLevel")
    if level:
        chat["reasoning_effort"] = LEVELS.get(str(level).upper(), str(level).lower())
    elif tc.get("thinkingBudget") not in (None, -1):
        notes.append(f"thinkingBudget {tc['thinkingBudget']} not sent")
    if gc.get("maxOutputTokens") is not None:
        chat["max_tokens"] = gc["maxOutputTokens"]
    for g, k in (("temperature", "temperature"), ("topP", "top_p"), ("stopSequences", "stop"),
                 ("presencePenalty", "presence_penalty"), ("frequencyPenalty", "frequency_penalty"),
                 ("seed", "seed")):
        if gc.get(g) is not None:
            chat[k] = gc[g]
    for g in ("topK", "candidateCount", "responseLogprobs", "logprobs", "responseModalities", "mediaResolution",
              "speechConfig", "imageConfig"):
        if g in gc:
            notes.append(f"generationConfig.{g} dropped")
    if gc.get("responseMimeType") == "application/json":
        schema = gc.get("responseJsonSchema") or (_lower_types(gc["responseSchema"]) if gc.get("responseSchema")
                                                  else None)
        chat["response_format"] = ({"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}
                                   if schema else {"type": "json_object"})
    if req.get("safetySettings"):
        notes.append("safetySettings dropped")
    if req.get("cachedContent"):
        notes.append("cachedContent dropped")
    chat["stream"] = True
    chat["stream_options"] = {"include_usage": True}
    ctx = {"stream": stream, "model": model, "thoughts": bool(tc.get("includeThoughts"))}
    return chat, ctx, notes


def _tool_messages(resps: list, pending: dict, ci: int) -> list:
    out = []
    for pi, fr in enumerate(resps):
        name = fr.get("name", "")
        cid = fr.get("id")
        q = pending.get(name) or []
        if cid and cid in q:
            q.remove(cid)
        elif not cid:
            cid = q.pop(0) if q else f"call_{ci}_{pi}"
        resp = fr.get("response")
        if isinstance(resp, dict) and set(resp) == {"output"} and isinstance(resp["output"], str):
            content = resp["output"]
        else:
            content = json.dumps(resp, ensure_ascii=False)
        out.append({"role": "tool", "tool_call_id": cid, "content": content})
    return out


def gemini_usage(u: dict | None) -> dict | None:
    if not u:
        return None
    pt, ct = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
    rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
    out = {"promptTokenCount": pt, "candidatesTokenCount": max(ct - rt, 0), "totalTokenCount":
           u.get("total_tokens") or pt + ct}
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached:
        out["cachedContentTokenCount"] = cached
    if rt:
        out["thoughtsTokenCount"] = rt
    return out


class GeminiWriter:
    """Builds Gemini answers from KIT's deltas. Streamed (`?alt=sse`): one `data:` event per reasoning delta (a
    `thought` part, only with `includeThoughts`) and per text delta as they come; calls are collected and sent
    complete (`args` an object, `id` = KIT's tool call id) in the last event, which also carries `finishReason` and
    `usageMetadata`. Unparseable arguments: the call is dropped and the finish reason is MALFORMED_FUNCTION_CALL
    (what Gemini itself answers for a bad call). Not streamed: one GenerateContentResponse."""

    def __init__(self, ctx: dict, rid: str | None = None, sse: bool = True):
        self.ctx = ctx
        self.rid = rid or new_id()
        self.sse = sse
        self.calls: dict[int, dict] = {}
        self.order: list[int] = []
        self.thought: list[str] = []
        self.text: list[str] = []
        self.chunks: list[dict] = []  # for a JSON-array stream (streamGenerateContent without alt=sse)
        self.notes: list = []

    def _chunk(self, parts: list | None, finish: str | None = None, usage=None) -> dict:
        cand: dict = {}
        if parts is not None:
            cand["content"] = {"parts": parts, "role": "model"}
        if finish:
            cand["finishReason"] = finish
        cand["index"] = 0
        obj: dict = {"candidates": [cand]}
        if usage:
            obj["usageMetadata"] = usage
        obj["modelVersion"] = self.ctx.get("model")
        obj["responseId"] = self.rid
        return obj

    def _emit(self, obj: dict) -> bytes:
        if self.sse:
            return b"data: " + jdump(obj).encode() + b"\r\n\r\n"
        self.chunks.append(obj)
        return b""

    def start(self) -> bytes:
        return b""

    def feed(self, evs: list) -> bytes:
        out = b""
        for ev in evs:
            if ev[0] == "reasoning":
                self.thought.append(ev[1])
                if self.ctx.get("thoughts"):
                    out += self._emit(self._chunk([{"text": ev[1], "thought": True}]))
            elif ev[0] == "content":
                self.text.append(ev[1])
                out += self._emit(self._chunk([{"text": ev[1]}]))
            else:
                _, idx, cid, name, args = ev
                if idx not in self.calls:
                    self.calls[idx] = {"id": cid, "name": name or "", "args": []}
                    self.order.append(idx)
                c = self.calls[idx]
                if cid and not c["id"]:
                    c["id"] = cid
                if name and not c["name"]:
                    c["name"] = name
                c["args"].append(args)
        return out

    def _call_parts(self) -> tuple[list, bool]:
        parts, bad = [], False
        for idx in self.order:
            c = self.calls[idx]
            raw = "".join(c["args"])
            try:
                args = json.loads(raw) if raw.strip() else {}
                if not isinstance(args, dict):
                    raise ValueError("not an object")
            except ValueError:
                bad = True
                self.notes.append(f"call {c['name']!r} with unparseable arguments dropped: {raw[:200]!r}")
                continue
            parts.append({"functionCall": {"id": c["id"] or f"call_{self.rid}_{idx}", "name": c["name"],
                                           "args": args}})
        return parts, bad

    def _finish_reason(self, finish: str | None, bad: bool) -> str:
        fr = FINISH.get(finish or "stop", "OTHER")
        if bad and fr == "STOP":
            fr = "MALFORMED_FUNCTION_CALL"
        return fr

    def finish(self, finish: str | None, usage: dict | None) -> bytes:
        parts, bad = self._call_parts()
        out = self._emit(self._chunk(parts or None, self._finish_reason(finish, bad), gemini_usage(usage)))
        if not self.sse:
            out = ("[" + ",\r\n".join(jdump(c) for c in self.chunks) + "]").encode()
        return out

    def fail(self, message: str, code: int = 500) -> bytes:
        """An error inside a stream: bare JSON, not a `data:` event, as Google's server sends it (the TS SDK raises an
        ApiError with `code` as its status only for a network chunk that is such a JSON object)."""
        err = {"error": {"code": code, "message": message, "status": GSTATUS.get(code, "UNKNOWN")}}
        if self.sse:
            return jdump(err).encode()
        return ("[" + ",\r\n".join([jdump(c) for c in self.chunks] + [jdump(err)]) + "]").encode()

    def final_response(self, finish: str | None, usage: dict | None) -> dict:
        parts: list = []
        if self.thought and self.ctx.get("thoughts"):
            parts.append({"text": "".join(self.thought), "thought": True})
        if self.text:
            parts.append({"text": "".join(self.text)})
        calls, bad = self._call_parts()
        parts += calls
        obj = self._chunk(parts or [{"text": ""}], self._finish_reason(finish, bad), gemini_usage(usage))
        return obj


def gemini_error(status: int, data: bytes) -> bytes:
    msg, _, _ = upstream_error_message(data)
    return jdump({"error": {"code": status, "message": msg, "status": GSTATUS.get(status, "UNKNOWN")}}).encode()


# ===================================================================================================================
# Recording
# ===================================================================================================================

class Recorder:
    def __init__(self, out: Path):
        self.out = out
        self.out.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.seq: dict[str, int] = {}
        self.inflight: set = set()

    def next_seq(self, rec_id: str) -> int:
        with self.lock:
            if rec_id not in self.seq:
                path = self.out / f"{rec_id}.jsonl"
                self.seq[rec_id] = sum(1 for _ in path.open()) if path.exists() else 0
            self.seq[rec_id] += 1
            return self.seq[rec_id]

    def write(self, rec_id: str, entry: dict) -> None:
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self.lock, (self.out / f"{rec_id}.jsonl").open("a", encoding="utf-8") as f:
            f.write(line)

    def flush_inflight(self, reason: str) -> int:
        """Write every call still open (the proxy is stopping): what was received so far, marked `proxy_shutdown`."""
        with self.lock:
            pending = list(self.inflight)
        n = 0
        for p in pending:
            if p.finish(proxy_shutdown=True, error=reason):
                n += 1
        return n


class Pending:
    """One call in flight: its entry and the bytes so far, written exactly once (by the request's thread when it
    ends, or at once by `flush_inflight` when the proxy stops)."""

    def __init__(self, recorder: Recorder, rec_id: str, entry: dict, translated: bool = False):
        self.recorder, self.rec_id, self.entry, self.translated = recorder, rec_id, entry, translated
        self.lock = threading.Lock()
        self.done = False
        self.resp = bytearray()  # what the client was sent
        self.up = bytearray()  # what KIT sent (translated calls only; else the same as resp)
        self.started = time.monotonic()
        self.first_byte: float | None = None
        self.conn = None  # upstream connection, closed when the client goes away
        self.client_gone = False
        self.final_sent = False
        with recorder.lock:
            recorder.inflight.add(self)

    def got_upstream(self, data: bytes) -> None:
        with self.lock:
            if self.first_byte is None:
                self.first_byte = time.monotonic() - self.started
            (self.up if self.translated else self.resp).extend(data)

    def sent(self, data: bytes) -> None:
        with self.lock:
            self.resp.extend(data)

    def finish(self, **extra) -> bool:
        with self.lock:
            if self.done:
                return False
            self.done = True
            e = self.entry
            e.update(extra)
            e.setdefault("status", None)
            e["ttfb_s"] = round(self.first_byte, 3) if self.first_byte is not None else None
            e["latency_s"] = round(time.monotonic() - self.started, 3)
            e.update(body_fields("resp", bytes(self.resp)))
            if self.translated:
                e.update(body_fields("upstream_resp", bytes(self.up)))
        self.recorder.write(self.rec_id, e)
        with self.recorder.lock:
            self.recorder.inflight.discard(self)
        return True

    def abort_upstream(self) -> None:
        conn = self.conn
        sock = getattr(conn, "sock", None) if conn is not None else None
        if sock is not None:
            try:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)  # the plain socket's, so a TLS read in progress ends
            except OSError:
                pass


# ===================================================================================================================
# HTTP
# ===================================================================================================================

class Handler(BaseHTTPRequestHandler):
    server_version = "mouseion-recorder"
    protocol_version = "HTTP/1.0"  # one call per connection; a stream ends when the connection closes

    def log_message(self, fmt: str, *args) -> None:  # quiet: the recording is the log
        pass

    # -- helpers
    def _read_body(self) -> bytes:
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            out = b""
            while True:
                line = self.rfile.readline()
                if not line:
                    break
                n = int(line.strip().split(b";")[0] or b"0", 16)
                if n == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                        pass
                    break
                out += self.rfile.read(n)
                self.rfile.readline()
            return out
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _send(self, status: int, body: bytes, ctype: str = "application/json") -> dict:
        """Send a whole answer; returns the headers sent (for the entry)."""
        headers = {"Content-Type": ctype, "Content-Length": str(len(body))}
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return headers

    def _start_stream(self, ctype: str = "text/event-stream") -> dict:
        headers = {"Content-Type": ctype, "Cache-Control": "no-cache"}
        self.send_response(200)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        return headers

    def _key(self, url_path: str) -> tuple[str, str, str]:
        """(token, where it came from, url_path without ?key=)."""
        token, key_in = "", ""
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token, key_in = auth[7:], "authorization"
        for h in KEY_HEADERS[1:]:
            if not token and self.headers.get(h):
                token, key_in = self.headers.get(h, ""), h
        q = KEY_QUERY.search(url_path)
        if q:
            if not token:
                token, key_in = q.group(0).split("=", 1)[1], "query"
            url_path = KEY_QUERY.sub(lambda m: m.group(1) if m.group(1) == "?" else "", url_path)
            url_path = url_path.replace("?&", "?").rstrip("?")
        return token, key_in, url_path

    def _watch_client(self, p: Pending) -> None:
        """Notice a client that hangs up while its answer is still being awaited (Grok Build exits with its turn
        summary open): stop the upstream call so the entry is written now, not when KIT finishes."""
        sock = self.connection
        while not p.done:
            try:
                r, _, _ = select.select([sock], [], [], 0.5)
            except (OSError, ValueError):
                return
            if not r or p.done:
                continue
            try:
                data = sock.recv(1, socket.MSG_PEEK)
            except OSError:
                data = b""
            if data:
                return  # the client sent more (not expected over HTTP/1.0); stop watching
            if p.final_sent:
                return  # it had everything and hung up first: not a disconnect
            p.client_gone = True
            p.abort_upstream()
            return

    # -- methods
    def do_GET(self) -> None:
        self._handle()

    def do_POST(self) -> None:
        self._handle()

    def do_HEAD(self) -> None:
        self._handle()

    def do_PUT(self) -> None:
        self._handle()

    def do_PATCH(self) -> None:
        self._handle()

    def do_DELETE(self) -> None:
        self._handle()

    def do_OPTIONS(self) -> None:
        self._handle()

    def _handle(self) -> None:
        cfg = self.server.cfg  # type: ignore[attr-defined]
        rec: Recorder = cfg["recorder"]
        method = self.command
        path = self.path
        m = re.match(r"^/r/([^/?]*)(.*)$", path)
        rec_id, root, bad_id = "default", False, False
        overflow_at = None
        if m and ID_RE.match(m.group(1)):
            rec_id, url_path = m.group(1), m.group(2)
            o = OVERFLOW_SEG.match(url_path)
            if o:
                overflow_at, url_path = int(o.group(1)), url_path[o.end():]
        elif path == "/v1" or path.startswith(("/v1/", "/v1?", "/v1beta/", "/v1alpha/")):
            url_path = path  # a base URL without /r/<id>: recorded into default.jsonl
        else:
            root, rec_id, url_path, bad_id = True, ROOT_LOG, path, bool(m)
        token, key_in, url_path = self._key(url_path)
        req_body = self._read_body()
        bare = url_path.split("?", 1)[0]
        is_v1 = bare == "/v1" or bare.startswith("/v1/")
        auth = "missing" if not token else ("ok" if hmac.compare_digest(token.encode(), cfg["client_key"].encode())
                                            else "wrong")
        entry: dict = {
            "seq": rec.next_seq(rec_id),
            "ts": time.time(),
            "method": method,
            "path": url_path[len("/v1"):] if is_v1 and not root else url_path,
            "url_path": url_path,
            "req_headers": {k: v for k, v in self.headers.items() if k.lower() not in KEY_HEADERS},
            **({"key_in": key_in} if key_in and key_in != "authorization" else {}),
            **body_fields("req", req_body),
        }
        if root:
            return self._root(rec, entry, bare, auth, bad_id)
        if auth != "ok":
            # A request without the key, or with a wrong one (Hermes's vision probes go out keyless): refused with
            # 401, never forwarded, but recorded, since what the harness sends is part of the wire. `auth` says which.
            return self._answer(rec, rec_id, entry, 401, jdump({"error": {"message": "bad key"}}).encode(),
                                {"auth": auth})
        if overflow_at is not None and method == "POST" and bare == OVERFLOW_PATH:
            est = prompt_estimate(req_body)
            if est > overflow_at:
                return self._answer(rec, rec_id, entry, 400, overflow_body(overflow_at, est),
                                    {"proxy_overflow": {"limit": overflow_at, "estimate": est,
                                                        "estimate_rule": "ceil(request body bytes / 4)"}})
        g = GEMINI_RE.match(bare)
        if method == "POST" and g:
            return self._translate(cfg, rec_id, entry, req_body, "gemini", g)
        if method == "POST" and bare == RESPONSES_PATH:
            return self._translate(cfg, rec_id, entry, req_body, "responses", None)
        if not is_v1:
            # A probe outside /v1 (Hermes asks /api/tags, /props, /version, ...; Claude Code `HEAD <base>`): not
            # forwarded, answered 404 here as the leaderboard's proxy did, and recorded so a replay can answer it
            # the same way. `path` is then the whole path after /r/<id>.
            return self._answer(rec, rec_id, entry, 404,
                                jdump({"error": {"message": "use /v1/... or /r/<id>/v1/..."}}).encode())
        self._forward(cfg, rec_id, entry, req_body, url_path[len("/v1"):])

    def _answer(self, rec: Recorder, rec_id: str, entry: dict, status: int, body: bytes, extra: dict | None = None,
                ctype: str = "application/json") -> None:
        try:
            headers = self._send(status, body, ctype)
        except OSError:
            headers = {}
            entry["client_disconnected"] = True
        entry.update({"status": status, "answered_by": "proxy", **(extra or {}), "resp_headers": headers,
                      "ttfb_s": 0.0, "latency_s": 0.0, **body_fields("resp", b"" if method_is_head(self) else body)})
        rec.write(rec_id, entry)

    def _root(self, rec: Recorder, entry: dict, bare: str, auth: str, bad_id: bool) -> None:
        """Outside /r/<id>/ and /v1/: never forwarded. Muse's catalog (with the key) gets an empty list, anything else
        404. Logged in _root.jsonl with the client address: the request names no trial, so time, address and user
        agent are all there is to match it to one."""
        entry["client"] = f"{self.client_address[0]}:{self.client_address[1]}"
        extra = {"auth": auth, **({"bad_recording_id": True} if bad_id else {})}
        if bare == MUSE_CATALOG and self.command == "GET":
            if auth != "ok":
                return self._answer(rec, ROOT_LOG, entry, 401, jdump({"error": {"message": "bad key"}}).encode(),
                                    extra)
            return self._answer(rec, ROOT_LOG, entry, 200, b'{"data":[]}', extra)
        self._answer(rec, ROOT_LOG, entry, 404, jdump({"error": {"message": "use /v1/... or /r/<id>/v1/..."}})
                     .encode(), extra)

    def _connect(self, cfg: dict):
        up = cfg["upstream"]
        conn_cls = http.client.HTTPSConnection if up.scheme == "https" else http.client.HTTPConnection
        return conn_cls(up.hostname, up.port, timeout=cfg["timeout"])

    def _forward(self, cfg: dict, rec_id: str, entry: dict, req_body: bytes, rest: str) -> None:
        """Pass-through: the body unchanged to KIT, the answer unchanged back."""
        method = self.command
        up = cfg["upstream"]
        p = Pending(cfg["recorder"], rec_id, entry)
        conn = p.conn = self._connect(cfg)
        headers = {
            "Authorization": f"Bearer {cfg['upstream_key']}",
            "User-Agent": USER_AGENT,
            "Accept": self.headers.get("Accept", "*/*"),
        }
        if req_body:
            headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
        threading.Thread(target=self._watch_client, args=(p,), daemon=True).start()
        extra: dict = {}
        try:
            conn.request(method, up.path.rstrip("/") + rest, body=req_body or None, headers=headers)
            resp = conn.getresponse()
            entry["status"] = resp.status
            entry["resp_headers"] = dict(resp.getheaders())
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP_BY_HOP:
                    self.send_header(k, v)
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                p.got_upstream(chunk)
                if bytes(p.resp[-16:]).rstrip().endswith(b"data: [DONE]"):
                    p.final_sent = True
                try:
                    self.wfile.write(chunk)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    extra["client_disconnected"] = True
                    break
        except Exception as e:  # upstream trouble: answer 502 if nothing was sent yet
            if p.client_gone:
                extra["client_disconnected"] = True
            else:
                extra["error"] = f"{type(e).__name__}: {e}"
                if "status" not in entry:
                    entry["status"] = 502
                    try:
                        self._send(502, jdump({"error": {"message": f"upstream: {type(e).__name__}"}}).encode())
                    except OSError:
                        pass
        finally:
            conn.close()
            if p.client_gone:
                extra["client_disconnected"] = True
            p.finish(**extra)

    def _translate(self, cfg: dict, rec_id: str, entry: dict, req_body: bytes, kind: str, g) -> None:
        """Responses or generateContent → Chat Completions at KIT → back. The harness's bytes stay in req_text and
        resp_text; KIT's in upstream_req_text and upstream_resp_text."""
        rec: Recorder = cfg["recorder"]
        entry["translated"] = kind
        errfn = gemini_error if kind == "gemini" else responses_error
        try:
            req = json.loads(req_body)
            if not isinstance(req, dict):
                raise ValueError("not a JSON object")
            if kind == "gemini":
                qs = parse_qs(urlsplit(entry["url_path"]).query)
                stream = g.group(3) == "streamGenerateContent"
                sse = stream and qs.get("alt", [""])[0] == "sse"
                chat, ctx, notes = gemini_to_chat(req, g.group(2), stream)
                writer = GeminiWriter(ctx, sse=sse)
                stream_ctype = "text/event-stream" if sse else "application/json; charset=UTF-8"
            else:
                chat, ctx, notes = responses_to_chat(req)
                writer = ResponsesWriter(ctx)
                stream_ctype = "text/event-stream"
        except Exception as e:  # not a request we can translate: answered here, never sent to KIT
            msg = f"proxy could not translate the request: {type(e).__name__}: {e}"
            body = (gemini_error(400, jdump({"detail": msg}).encode()) if kind == "gemini"
                    else jdump({"error": {"message": msg, "type": "invalid_request_error", "param": None,
                                          "code": None}}).encode())
            return self._answer(rec, rec_id, entry, 400, body, {"error": msg})
        up_body = jdump(chat).encode()
        entry["upstream_path"] = "/chat/completions"
        entry.update(body_fields("upstream_req", up_body))
        if notes:
            entry["translation_notes"] = notes
        p = Pending(rec, rec_id, entry, translated=True)
        conn = p.conn = self._connect(cfg)
        up = cfg["upstream"]
        headers = {"Authorization": f"Bearer {cfg['upstream_key']}", "User-Agent": USER_AGENT,
                   "Accept": "text/event-stream", "Content-Type": "application/json"}
        threading.Thread(target=self._watch_client, args=(p,), daemon=True).start()
        extra: dict = {}
        parser = ChatStream()
        streaming = ctx["stream"]

        def send(data: bytes) -> bool:
            if not data:
                return True
            p.sent(data)
            try:
                self.wfile.write(data)
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError):
                extra["client_disconnected"] = True
                return False

        # Gemini CLI gives up on a request whose response headers take over 60 s (its undici setting), and KIT may
        # take that long before its own (39 s seen 2026-11-26): for the TypeScript SDK's clients (`gl-node` in
        # x-goog-api-client) a streamed Gemini answer starts at once, and a KIT error then comes as Google sends an
        # error mid-stream, bare JSON, which the SDK raises as an ApiError with KIT's status (429/5xx retried).
        # Go clients (Antigravity) have no such limit and get KIT's status as before.
        early = (kind == "gemini" and streaming and writer.sse
                 and "gl-node" in (self.headers.get("x-goog-api-client") or ""))
        try:
            if early:
                entry["status"] = 200
                entry["resp_headers"] = self._start_stream(stream_ctype)
            conn.request("POST", up.path.rstrip("/") + "/chat/completions", body=up_body, headers=headers)
            resp = conn.getresponse()
            entry["upstream_status"] = resp.status
            entry["upstream_resp_headers"] = dict(resp.getheaders())
            if resp.status != 200:
                data = resp.read()
                p.got_upstream(data)
                p.final_sent = True
                if early:
                    send(writer.fail(upstream_error_message(data)[0], resp.status))
                    return
                body = errfn(resp.status, data)
                entry["status"] = resp.status
                entry["resp_headers"] = self._send(resp.status, body)
                p.sent(body)
                return
            if streaming:
                if not early:
                    entry["status"] = 200
                    entry["resp_headers"] = self._start_stream(stream_ctype)
                if not send(writer.start()):
                    return
            ok = True
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                p.got_upstream(chunk)
                out = writer.feed(parser.feed(chunk))
                if streaming and not send(out):
                    ok = False
                    break
            if not ok:
                return
            out = writer.feed(parser.close())
            if streaming and not send(out):
                return
            if p.client_gone:
                return
            notes += [n for n in writer.notes if n not in notes]
            if parser.complete:
                if streaming:
                    p.final_sent = True
                    send(writer.finish(parser.finish, parser.usage))
                else:
                    body = jdump(writer.final_response(parser.finish, parser.usage)).encode()
                    entry["status"] = 200
                    p.final_sent = True
                    entry["resp_headers"] = self._send(200, body, "application/json" if kind == "responses"
                                                       else "application/json; charset=UTF-8")
                    p.sent(body)
            else:
                why = (f"upstream error in the stream: {jdump(parser.error)[:300]}" if parser.error is not None
                       else "upstream stream ended before a finish reason")
                extra["error"] = why
                if streaming and parser.error is not None:
                    send(writer.fail(upstream_error_message(jdump({"error": parser.error}).encode())[0]))
                elif not streaming:
                    body = errfn(502, jdump({"detail": why}).encode())
                    entry["status"] = 502
                    entry["resp_headers"] = self._send(502, body)
                    p.sent(body)
                # a streamed answer cut by KIT is cut for the client too: no completion event (clients retry)
        except Exception as e:
            if p.client_gone:
                extra["client_disconnected"] = True
            else:
                extra["error"] = f"{type(e).__name__}: {e}"
                if early and "upstream_status" not in entry:  # KIT never answered: a retryable error event
                    p.final_sent = True
                    send(writer.fail(f"upstream: {type(e).__name__}", 502))
                elif entry.get("status") is None:
                    entry["status"] = 502
                    try:
                        body = errfn(502, jdump({"detail": f"upstream: {type(e).__name__}"}).encode())
                        entry["resp_headers"] = self._send(502, body)
                        p.sent(body)
                    except OSError:
                        pass
        finally:
            conn.close()
            if p.client_gone:
                extra["client_disconnected"] = True
            if notes:
                entry["translation_notes"] = notes
            p.finish(**extra)


def method_is_head(h: BaseHTTPRequestHandler) -> bool:
    return h.command == "HEAD"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listen", action="append", required=True, help="host:port; repeat for several")
    ap.add_argument("--upstream", required=True, help="upstream base URL ending in /v1 (or its equivalent)")
    ap.add_argument("--upstream-key-env", required=True, help="name of the variable holding the upstream key")
    ap.add_argument("--env-file", type=Path, help="read the upstream key from this env file instead of the environment")
    ap.add_argument("--key-file", type=Path, required=True, help="file with the key clients must send")
    ap.add_argument("--out", type=Path, required=True, help="folder for <recording id>.jsonl files")
    ap.add_argument("--timeout", type=float, default=3600.0, help="upstream socket timeout in seconds")
    args = ap.parse_args(argv)

    upstream_key = read_env_file(args.env_file, args.upstream_key_env) if args.env_file else os.environ.get(args.upstream_key_env)
    if not upstream_key:
        print(f"no upstream key in {args.upstream_key_env}", file=sys.stderr)
        return 2
    client_key = args.key_file.expanduser().read_text().strip()
    if len(client_key) < 16:
        print("client key too short", file=sys.stderr)
        return 2
    recorder = Recorder(args.out.expanduser())
    cfg = {
        "upstream": urlsplit(args.upstream),
        "upstream_key": upstream_key,
        "client_key": client_key,
        "recorder": recorder,
        "timeout": args.timeout,
    }
    servers = []
    for spec in args.listen:
        host, port = spec.rsplit(":", 1)
        srv = ThreadingHTTPServer((host, int(port)), Handler)
        srv.daemon_threads = True
        srv.cfg = cfg  # type: ignore[attr-defined]
        servers.append(srv)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"listening on {host}:{port} -> {args.upstream}", file=sys.stderr, flush=True)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    while not stop.wait(1.0):
        pass
    for srv in servers:  # no new calls; then write the open ones as they stand
        srv.shutdown()
        srv.server_close()
    n = recorder.flush_inflight("proxy shut down before the answer ended")
    print(f"stopped; {n} open call(s) written", file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
