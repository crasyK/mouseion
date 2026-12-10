#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Aider 0.86.2 static check (never a real model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Aider sends three kinds of request: main (streamed), commit message and summary (not streamed, told apart by their
system message). The stub keeps one queue of replies per kind (`replies: {main: [...], commit: [...], summary:
[...]}`), so the summarizer thread's timing doesn't shift the answers. A streamed reply comes in KIT's shape (a role
chunk, `reasoning_content` deltas, `content` deltas, the finish chunk, a usage chunk, `[DONE]`); a side reply is one
JSON completion. A reply:

    {"reasoning": "...", "content": "..." | null, "finish": "stop" | "length", "pieces": 3,
     "reasoning_key": "reasoning",              # send the reasoning under this delta key instead
     "tool_calls": [{"id", "name", "arguments"}],   # streamed tool-call deltas (Aider ignores them)
     "no_choices": true,                        # a side reply without choices
     "status": 500, "error": "text"}            # an HTTP error instead
    {..., "delay": 1.5}                         # answer after this many seconds (timing only)

A kind whose queue is empty gets "Done." (main) or "chore: update files" (commit) or "I asked you to do things."
(summary). Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
DEFAULT = {"main": {"content": "Done."}, "commit": {"content": "chore: update files"},
           "summary": {"content": "I asked you to do things."}, "other": {"content": "?"}}


def split(text: str, n: int) -> list[str]:
    if not text:
        return []
    n = max(1, min(n, len(text)))
    k = -(-len(text) // n)
    return [text[i:i + k] for i in range(0, len(text), k)]


def kind_of(req: dict) -> str:
    if req.get("stream"):
        return "main"
    first = ((req.get("messages") or [{}])[0] or {}).get("content") or ""
    if first.startswith("You are an expert software engineer that generates concise"):
        return "commit"
    if first.startswith("*Briefly* summarize"):
        return "summary"
    return "other"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status: int, ctype: str, data: bytes) -> None:
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        kind = kind_of(req)
        cfg = self.server.cfg
        with LOCK:
            q = cfg["queues"].setdefault(kind, [])
            r = q.pop(0) if q else DEFAULT[kind]
            cfg["n"] += 1
            i = cfg["n"]
            if cfg["log"]:
                with open(cfg["log"], "a") as f:
                    f.write(json.dumps({"n": i, "kind": kind, "path": self.path}, ensure_ascii=False) + "\n")
        if r.get("delay"):
            time.sleep(float(r["delay"]))
        model = req.get("model", "kit.glm-5.3-flash")
        if "status" in r:
            self._send(r["status"], "application/json",
                       json.dumps({"error": {"message": r.get("error", "error"), "type": "server_error"}}).encode())
            return
        cid = f"chatcmpl-stub{i}"
        if not req.get("stream"):
            if r.get("no_choices"):
                obj = {"id": cid, "object": "chat.completion", "created": 1795592368, "model": model, "choices": []}
            else:
                message = {"role": "assistant", "content": r.get("content")}
                if r.get("reasoning"):
                    message["reasoning_content"] = r["reasoning"]
                obj = {"id": cid, "object": "chat.completion", "created": 1795592368, "model": model,
                       "choices": [{"index": 0, "message": message, "finish_reason": r.get("finish", "stop")}],
                       "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}}
            self._send(200, "application/json", json.dumps(obj, ensure_ascii=False).encode())
            return
        pieces = r.get("pieces", 2)
        chunks = []

        def chunk(delta, finish=None, usage=None, empty=False):
            obj = {"id": cid, "object": "chat.completion.chunk", "created": 1795592368, "model": model,
                   "choices": [] if empty else [{"index": 0, "delta": delta, "finish_reason": finish}]}
            if usage:
                obj["usage"] = usage
            chunks.append(b"data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n")

        chunk({"role": "assistant", "content": ""})
        key = r.get("reasoning_key", "reasoning_content")
        for p in split(r.get("reasoning", ""), pieces):
            chunk({key: p})
        for p in split(r.get("content") or "", pieces):
            chunk({"content": p})
        for j, c in enumerate(r.get("tool_calls", [])):
            chunk({"tool_calls": [{"index": j, "id": c["id"], "type": "function",
                                   "function": {"name": c["name"], "arguments": ""}}]})
            chunk({"tool_calls": [{"index": j, "function": {"arguments": c["arguments"]}}]})
        chunk({}, r.get("finish", "tool_calls" if r.get("tool_calls") else "stop"))
        chunk(None, usage={"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}, empty=True)
        chunks.append(b"data: [DONE]\n\n")
        data = b"".join(chunks)
        self._send(200, "text/event-stream", data)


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
    srv.cfg = {"queues": {k: list(v) for k, v in scen.get("replies", {}).items()}, "log": a.log, "n": 0}
    srv.serve_forever()


if __name__ == "__main__":
    main()
