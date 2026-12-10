#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Mistral Vibe 3.1.5 static check (never a real
model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Vibe streams every request. The stub answers them in order from the scenario's `replies` and writes each in KIT's
streamed shape (a role chunk with `content: ""`, `reasoning_content` deltas, `content` deltas, tool-call deltas with
`type` and `index` in every chunk, the finish chunk, a usage chunk, `[DONE]`; checked against KIT's streams in
Mouseion's recordings). A reply:

    {"reasoning": "...", "content": "...", "pieces": 2,
     "reasoning_key": "reasoning",                  # the reasoning under vLLM's newer key instead
     "tool_calls": [{"id", "name", "arguments", "index"?}],   # each streamed as a head chunk and argument pieces
                                                    # (a call without "name" streams name "")
     "finish": "stop" | "tool_calls" | "length",
     "prompt_tokens": 1234,                         # the usage chunk's input size (default: request bytes / 4)
     "status": 500, "error": "text", "retry_after": "0"}      # an HTTP error instead

When `replies` is empty, the answer is "Done." with no calls. Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()


def split(text: str, n: int) -> list[str]:
    if not text:
        return []
    n = max(1, min(n, len(text)))
    k = -(-len(text) // n)
    return [text[i:i + k] for i in range(0, len(text), k)]


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status: int, ctype: str, data: bytes, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("content-type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(404, "application/json", b'{"detail":"Not Found"}')

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        cfg = self.server.cfg
        with LOCK:
            q = cfg["replies"]
            r = q.pop(0) if q else {"content": "Done."}
            cfg["n"] += 1
            i = cfg["n"]
            if cfg["log"]:
                with open(cfg["log"], "a") as f:
                    f.write(json.dumps({"n": i, "path": self.path, "tools": bool(req.get("tools")),
                                        "effort": req.get("reasoning_effort")}) + "\n")
        model = req.get("model", "kit.glm-5.3-flash")
        if "status" in r:
            extra = {"retry-after": r["retry_after"]} if "retry_after" in r else {}
            self._send(r["status"], "application/json",
                       json.dumps({"error": {"message": r.get("error", "error"), "type": "server_error"}}).encode(),
                       extra)
            return
        cid = f"chatcmpl-stub{i}"
        chunks = []

        def chunk(delta, finish=None, usage=None, empty=False):
            obj = {"id": cid, "object": "chat.completion.chunk", "created": 1795592368, "model": model,
                   "choices": [] if empty else [{"index": 0, "delta": delta, "finish_reason": finish}]}
            if usage:
                obj["usage"] = usage
            chunks.append(b"data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n")

        pieces = r.get("pieces", 2)
        chunk({"role": "assistant", "content": ""})
        key = r.get("reasoning_key", "reasoning_content")
        for p in split(r.get("reasoning", ""), pieces):
            chunk({key: p})
        for p in split(r.get("content") or "", pieces):
            chunk({"content": p})
        for j, c in enumerate(r.get("tool_calls", [])):
            idx = c.get("index", j)
            head = {"index": idx, "type": "function", "function": {"name": c.get("name", ""), "arguments": ""}}
            if c.get("id") is not None:
                head["id"] = c["id"]
            chunk({"tool_calls": [head]})
            for p in split(c["arguments"], pieces):
                chunk({"tool_calls": [{"index": idx, "type": "function", "function": {"arguments": p}}]})
        chunk({}, r.get("finish", "tool_calls" if r.get("tool_calls") else "stop"))
        pt = r.get("prompt_tokens", len(body) // 4)
        chunk(None, usage={"prompt_tokens": pt, "completion_tokens": 10, "total_tokens": pt + 10,
                           "prompt_tokens_details": {"cached_tokens": 0}}, empty=True)
        chunks.append(b"data: [DONE]\n\n")
        self._send(200, "text/event-stream; charset=utf-8", b"".join(chunks))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    assert host.startswith("127."), "loopback only"
    scen = json.load(open(a.script))
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": list(scen.get("replies", [])), "log": a.log, "n": 0}
    srv.serve_forever()


if __name__ == "__main__":
    main()
