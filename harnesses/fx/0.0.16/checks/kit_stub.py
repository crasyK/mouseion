#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the fx 0.0.16 static check (never a real model).
Copied from harnesses/codex/0.162.1/checks/kit_stub.py; fx additions: `headers` on an error reply (e.g. Retry-After),
`content_null_role` (the role chunk without `"content": ""`).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Answers the n-th `POST …/chat/completions` with the n-th reply of the scenario's `replies`, streamed in KIT's shape
(`data:` chunks: a role chunk, `reasoning_content` deltas, `content` deltas, tool call deltas with id and name first,
the finish chunk, a usage chunk, `[DONE]`). A reply:

    {"reasoning": "...", "content": "...", "calls": [{"id": "call_x", "name": "exec_command", "arguments": "{...}"}],
     "finish": "tool_calls" | "stop" | "length",  "usage": {"prompt_tokens": n, "completion_tokens": n},
     "status": 500, "error": "text"            # an HTTP error instead of a stream
     "headers": {"retry-after": "1"}           # extra headers on that error
     "cut": true                                # the stream ends without a finish reason (no [DONE])
     "drop": true                               # with "cut": the connection is closed without the final chunk
     "pieces": 3,                               # split each text into this many deltas (default 2)
     "deltas": [["reasoning", "a"], ["content", "b"], {"call": 0, "id": "call_x", "name": "n", "arguments": "{"}]}
                                                # an explicit delta sequence (before any reasoning/content/calls)

The recording proxy (proxy/recorder.py, a test instance) sits between fx and this stub and passes Chat Completions
through unchanged. Stdlib only; listens on loopback only.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0}


def split(text: str, n: int) -> list[str]:
    if not text:
        return []
    n = max(1, min(n, len(text)))
    k = -(-len(text) // n)
    return [text[i:i + k] for i in range(0, len(text), k)]


def chunk(cid: str, model: str, delta: dict | None, finish=None, usage=None) -> bytes:
    obj = {"id": cid, "object": "chat.completion.chunk", "created": 1795592368, "model": model,
           "choices": [] if delta is None else [{"index": 0, "delta": delta, **({"finish_reason": finish} if finish else {})}]}
    if usage is not None:
        obj["usage"] = usage
    return f"data: {json.dumps(obj, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        with LOCK:
            i = STATE["n"]
            STATE["n"] += 1
        cfg = self.server.cfg
        if cfg["log"]:
            with LOCK, open(cfg["log"], "a") as f:
                f.write(json.dumps({"n": i, "path": self.path, "body": body.decode()}, ensure_ascii=False) + "\n")
        replies = cfg["replies"]
        if i >= len(replies):
            r = {"content": "(the script has no more replies)", "finish": "stop"}
        else:
            r = replies[i]
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        model = req.get("model", "kit.glm-5.3-flash")
        if "status" in r:
            data = json.dumps({"error": {"message": r.get("error", "scripted error"), "type": "server_error",
                                         "code": r["status"]}}).encode()
            self.send_response(r["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            for k, v in (r.get("headers") or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
            return
        cid = f"chatcmpl-stub-{i}"
        pieces = r.get("pieces", 2)
        out = [chunk(cid, model, {"role": "assistant"} if r.get("content_null_role") else {"role": "assistant", "content": ""})]
        if "deltas" in r:  # an explicit sequence: ["reasoning"|"content", text] or {"call": k, "id", "name", "arguments"}
            for d in r["deltas"]:
                if isinstance(d, list):
                    key = "reasoning_content" if d[0] == "reasoning" else "content"
                    out.append(chunk(cid, model, {key: d[1]}))
                else:
                    tc = {"index": d["call"]}
                    if "id" in d:
                        tc.update({"id": d["id"], "type": "function", "function": {"name": d["name"], "arguments": d.get("arguments", "")}})
                    else:
                        tc.update({"type": "function", "function": {"arguments": d.get("arguments", "")}})
                    out.append(chunk(cid, model, {"tool_calls": [tc]}))
        for p in split(r.get("reasoning", ""), pieces):
            out.append(chunk(cid, model, {"reasoning_content": p}))
        for p in split(r.get("content", ""), pieces):
            out.append(chunk(cid, model, {"content": p}))
        for k, c in enumerate(r.get("calls", [])):
            out.append(chunk(cid, model, {"tool_calls": [{"index": k, "id": c["id"], "type": "function",
                                                          "function": {"name": c["name"], "arguments": ""}}]}))
            for p in split(c.get("arguments", ""), pieces):
                out.append(chunk(cid, model, {"tool_calls": [{"function": {"arguments": p}, "type": "function",
                                                              "index": k}]}))
        if not r.get("cut"):
            finish = r.get("finish") or ("tool_calls" if r.get("calls") or any(isinstance(d, dict) for d in r.get("deltas", [])) else "stop")
            out.append(chunk(cid, model, {}, finish))
            u = r.get("usage") or {}
            pt, ct = u.get("prompt_tokens", 1000 + 10 * i), u.get("completion_tokens", 50)
            out.append(chunk(cid, model, None, usage={"completion_tokens": ct, "prompt_tokens": pt,
                                                      "total_tokens": u.get("total_tokens", pt + ct),
                                                      "completion_tokens_details": {"reasoning_tokens": u.get("reasoning_tokens", 10)},
                                                      "prompt_tokens_details": {"cached_tokens": 0}}))
            out.append(b"data: [DONE]\n\n")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("transfer-encoding", "chunked")
        self.end_headers()
        for b in out:
            self.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n")
            self.wfile.flush()
            time.sleep(0.002)
        if r.get("cut") and r.get("drop"):
            import socket as _s
            self.connection.shutdown(_s.SHUT_RDWR)
            self.close_connection = True
            return
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()
        if r.get("cut"):
            self.close_connection = True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        print("loopback only", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": json.load(open(a.script))["replies"], "log": a.log}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
