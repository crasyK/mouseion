#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the OpenHands SDK 1.64.1 static check (never a real
model). OpenHands sends unstreamed requests, so the stub answers with one JSON body in KIT's shape (`reasoning_content`
beside `content`, `tool_calls`, `finish_reason`, `usage`).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Answers the n-th `POST …/chat/completions` with the n-th reply of the scenario's `replies`:

    {"reasoning": "...", "content": "..." | null, "calls": [{"id": "call_x", "name": "terminal", "arguments": "{...}"}],
     "finish": "tool_calls" | "stop" | "length",  "usage": {"prompt_tokens": n, "completion_tokens": n},
     "status": 500, "error": "text", "headers": {"retry-after": "1"}}    # an HTTP error instead of a completion

`{APP}` in an argument text is replaced by the task folder (the scenario's `app`). The recording proxy
(proxy/recorder.py, a test instance) sits between OpenHands and this stub. Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0}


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
        r = replies[i] if i < len(replies) else {"content": "(the script has no more replies)"}
        r = json.loads(json.dumps(r).replace("{APP}", cfg["app"]))
        try:
            model = json.loads(body).get("model", "kit.glm-5.3-flash")
        except ValueError:
            model = "kit.glm-5.3-flash"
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
        msg = {"role": "assistant", "content": r.get("content")}
        if "reasoning" in r:
            msg["reasoning_content"] = r["reasoning"]
        calls = r.get("calls") or []
        if calls:
            msg["tool_calls"] = [{"id": c["id"], "type": "function", "function": {"name": c["name"],
                                                                                 "arguments": c["arguments"]}}
                                 for c in calls]
        u = r.get("usage") or {}
        pt, ct = u.get("prompt_tokens", 1000 + 10 * i), u.get("completion_tokens", 50)
        obj = {"id": f"chatcmpl-stub-{i}", "object": "chat.completion", "created": 1795592368, "model": model,
               "choices": [{"index": 0, "message": msg,
                            "finish_reason": r.get("finish") or ("tool_calls" if calls else "stop")}],
               "usage": {"completion_tokens": ct, "prompt_tokens": pt, "total_tokens": pt + ct,
                         "completion_tokens_details": {"reasoning_tokens": 10},
                         "prompt_tokens_details": {"cached_tokens": 0}}}
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--app", default="/app")
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        print("loopback only", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": json.load(open(a.script))["replies"], "log": a.log, "app": a.app}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
