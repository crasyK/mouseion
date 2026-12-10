#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Code Puppy 0.0.971 static check (never a real
model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Code Puppy streams every agent request and sends its compaction summary unstreamed. Each request takes the first
unused entry of the scenario's `replies` whose `match` occurs in the body (null or absent matches anything) and whose
`not` does not:

    {"match": "Your ID is `planning-agent-", "not": "...",
     "reply": {"reasoning": "...", "content": "...", "pieces": 2,
               "tool_calls": [{"id", "name", "arguments"}],     # streamed as a head chunk and argument pieces
               "chunks": [{delta}, ...],                         # instead: these deltas verbatim, in this order
               "delay": 0.05,                                    # seconds between written chunks (default: one write)
               "finish": "stop" | "tool_calls" | "length",
               "prompt_tokens": 1234,                            # the usage's input size (default: request bytes / 4)
               "status": 500, "error": "text", "retry_after": "0"}}   # an HTTP error instead

Streamed answers are written in KIT's shape (a role chunk with `content: ""`, `reasoning_content` deltas, `content`
deltas, tool-call deltas with `type` and `index`, the finish chunk, a usage chunk, `[DONE]`, as Mistral Vibe's stub,
which was checked against KIT's streams in Mouseion's recordings); unstreamed ones as one chat.completion object.
`{HANDLE}` in a reply is replaced by the newest spill handle the request shows. When no entry is left the answer is "Done." with no calls. Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import re
import threading
import time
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

    def _send(self, status: int, ctype: str, data: bytes | list[bytes], extra: dict | None = None,
              delay: float = 0.0) -> None:
        parts = data if isinstance(data, list) else [data]
        self.send_response(status)
        self.send_header("content-type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(sum(len(x) for x in parts)))
        self.end_headers()
        if not delay:
            self.wfile.write(b"".join(parts))
            return
        for x in parts:  # one write per SSE event, with a pause, as a model's stream arrives
            self.wfile.write(x)
            self.wfile.flush()
            time.sleep(delay)

    def do_GET(self):
        self._send(404, "application/json", b'{"detail":"Not Found"}')

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        text = body.decode("utf-8", "replace")
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        cfg = self.server.cfg
        with LOCK:
            r, idx = {"content": "Done."}, None
            for i, e in enumerate(cfg["replies"]):
                if cfg["used"][i]:
                    continue
                if e.get("match") is not None and e["match"] not in text:
                    continue
                if e.get("not") is not None and e["not"] in text:
                    continue
                cfg["used"][i] = True
                r, idx = e["reply"], i
                break
            cfg["n"] += 1
            k = cfg["n"]
            if cfg["log"]:
                with open(cfg["log"], "a") as f:
                    f.write(json.dumps({"n": k, "path": self.path, "entry": idx, "stream": req.get("stream")}) + "\n")
        model = req.get("model", "kit.glm-5.3-flash")
        if "{HANDLE}" in json.dumps(r):  # the newest spill handle in the request (a per-run UUIDv7)
            hs = re.findall(r"stored to handle '([^']+)'", text)
            r = json.loads(json.dumps(r).replace("{HANDLE}", hs[-1] if hs else "none"))
        if "status" in r:
            extra = {"retry-after": r["retry_after"]} if "retry_after" in r else {}
            self._send(r["status"], "application/json",
                       json.dumps({"error": {"message": r.get("error", "error"), "type": "server_error"}}).encode(),
                       extra)
            return
        cid = f"chatcmpl-stub{k}"
        calls = r.get("tool_calls", [])
        finish = r.get("finish", "tool_calls" if calls else "stop")
        pt = r.get("prompt_tokens", len(body) // 4)
        usage = {"prompt_tokens": pt, "completion_tokens": 10, "total_tokens": pt + 10,
                 "prompt_tokens_details": {"cached_tokens": 0}}
        if not req.get("stream"):
            msg = {"role": "assistant", "content": r.get("content"), "reasoning_content": r.get("reasoning") or None}
            if calls:
                msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                      "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]
            obj = {"id": cid, "object": "chat.completion", "created": 1795592368, "model": model,
                   "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage}
            self._send(200, "application/json", json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())
            return
        chunks = []

        def chunk(delta, fin=None, use=None, empty=False):
            obj = {"id": cid, "object": "chat.completion.chunk", "created": 1795592368, "model": model,
                   "choices": [] if empty else [{"index": 0, "delta": delta, "finish_reason": fin}]}
            if use:
                obj["usage"] = use
            chunks.append(b"data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n")

        pieces = r.get("pieces", 2)
        chunk({"role": "assistant", "content": ""})
        if "chunks" in r:
            for d in r["chunks"]:
                chunk(d)
        else:
            for p in split(r.get("reasoning", ""), pieces):
                chunk({"reasoning_content": p})
            for p in split(r.get("content") or "", pieces):
                chunk({"content": p})
            for j, c in enumerate(calls):
                head = {"index": j, "id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": ""}}
                chunk({"tool_calls": [head]})
                for p in split(c["arguments"], pieces):
                    chunk({"tool_calls": [{"index": j, "type": "function", "function": {"arguments": p}}]})
        chunk({}, finish)
        chunk(None, use=usage, empty=True)
        chunks.append(b"data: [DONE]\n\n")
        self._send(200, "text/event-stream; charset=utf-8", chunks, delay=float(r.get("delay") or 0))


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
    reps = list(scen.get("replies", []))
    srv.cfg = {"replies": reps, "used": [False] * len(reps), "log": a.log, "n": 0}
    srv.serve_forever()


if __name__ == "__main__":
    main()
