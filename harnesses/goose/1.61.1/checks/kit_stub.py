#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Goose 1.61.1 static check (never a real model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Replies are taken per kind, each kind in its own order: `compact` (a compaction's summary request: its last user
message holds Goose's compaction instruction) and `replies` (everything else: the main loop). A reply:

    {"reasoning": "...", "content": "...", "calls": [{"id": "call_x", "name": "shell", "arguments": "{...}"}],
     "finish": "tool_calls" | "stop" | "length" | null,  "usage": {"prompt_tokens": n, "completion_tokens": n,
     "total_tokens": n},
     "status": 500, "error": "text"            # an HTTP error instead of a stream
     "cut": true                                # the connection drops after the chunks (no finish, no [DONE])
     "delay": 0.5                               # seconds before the first byte
     "pieces": 3,                               # split each text into this many deltas (default 2)
     "no_usage": true                           # no usage chunk
     "kit_merge": true                          # KIT's chunking: the last content delta rides in the chunk of the
                                                # first call's first delta, the finish chunk is preceded by a
                                                # `stop_reason` on the last arguments delta
     "text_in_calls": "..."                     # a content delta between the calls' deltas (the model talking on)
     "text_after": "..."                        # a content delta after the finish chunk, before the usage chunk

Streams in KIT's shape (`data:` chunks: a role chunk, `reasoning_content` deltas, `content` deltas, tool call deltas
with id and name first, the finish chunk, a usage chunk, `[DONE]`). `GET /v1/models` answers a KIT-shaped list (only
the built-in `openai` provider asks). Mouseion's recorder (a test instance) sits between Goose and this stub. Stdlib
only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
COUNT: dict[str, int] = {}
COMPACT_START = "This conversation is being compacted to free up context."
COMPACT_DEFAULT = {"content": "```json\n{\"user_intent\": [\"scripted\"], \"current_work\": \"scripted summary\"}\n```"}
MODELS = {"data": [{"id": "kit.glm-5.3-flash", "name": "GLM 5.3 Flash", "owned_by": "openai", "object": "model"}]}


def kind(req: dict) -> str:
    msgs = req.get("messages") or []
    last = msgs[-1].get("content") if msgs and isinstance(msgs[-1], dict) else ""
    if isinstance(last, str) and COMPACT_START in last:
        return "compact"
    return "replies"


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

    def send_json(self, status: int, obj) -> None:
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            return self.send_json(200, MODELS)
        self.send_response(404)
        self.send_header("content-length", "0")
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        k = kind(req)
        cfg = self.server.cfg
        with LOCK:
            i = COUNT.get(k, 0)
            COUNT[k] = i + 1
            if cfg["log"]:
                with open(cfg["log"], "a") as f:
                    f.write(json.dumps({"kind": k, "n": i, "path": self.path, "body": body.decode()}, ensure_ascii=False) + "\n")
        replies = cfg["script"].get(k) or []
        default = COMPACT_DEFAULT if k == "compact" else {"content": "(the script has no more replies)", "finish": "stop"}
        r = replies[i] if i < len(replies) else default
        if r.get("delay"):
            time.sleep(r["delay"])
        model = r.get("model", req.get("model", "kit.glm-5.3-flash"))
        if "status" in r:
            return self.send_json(r["status"], {"error": {"message": r.get("error", "scripted error"), "type": "server_error",
                                                          "code": r["status"]}})
        cid = f"chatcmpl-stub-{k}-{i}"
        pieces = r.get("pieces", 2)
        out = [chunk(cid, model, {"role": "assistant", "content": ""})]
        for p in split(r.get("reasoning", ""), pieces):
            out.append(chunk(cid, model, {"reasoning_content": p}))
        texts = split(r.get("content", ""), pieces)
        merge = r.get("kit_merge") and r.get("calls") and texts
        for p in texts[:-1] if merge else texts:
            out.append(chunk(cid, model, {"content": p}))
        for j, c in enumerate(r.get("calls", [])):
            first = {"tool_calls": [{"index": j, "id": c["id"], "type": "function",
                                     "function": {"name": c["name"], "arguments": ""}}]}
            if merge and j == 0:
                first = {"content": texts[-1], **first}
            out.append(chunk(cid, model, first))
            if j == 0 and r.get("text_in_calls"):
                out.append(chunk(cid, model, {"content": r["text_in_calls"]}))
            for p in split(c.get("arguments", ""), pieces):
                out.append(chunk(cid, model, {"tool_calls": [{"function": {"arguments": p}, "type": "function", "index": j}]}))
        if merge:  # vLLM's stop_reason on the last delta
            last = json.loads(out[-1].decode()[len("data: "):])
            last["choices"][0] = {"stop_reason": 154829, **last["choices"][0]}
            out[-1] = f"data: {json.dumps(last, ensure_ascii=False, separators=(',', ':'))}\n\n".encode()
        if not r.get("cut"):
            finish = r["finish"] if "finish" in r else ("tool_calls" if r.get("calls") else "stop")
            if finish:
                out.append(chunk(cid, model, {}, finish))
            if r.get("text_after"):
                out.append(chunk(cid, model, {"content": r["text_after"]}))
            if not r.get("no_usage"):
                u = r.get("usage") or {}
                pt, ct = u.get("prompt_tokens", 1000 + 10 * i), u.get("completion_tokens", 50)
                out.append(chunk(cid, model, None, usage={"completion_tokens": ct, "prompt_tokens": pt,
                                                         "total_tokens": u.get("total_tokens", pt + ct),
                                                         "completion_tokens_details": {"reasoning_tokens": 10},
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
        if r.get("cut"):
            self.close_connection = True  # an incomplete chunked body
            return
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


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
    srv.daemon_threads = True
    srv.cfg = {"script": json.load(open(a.script)), "log": a.log}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
