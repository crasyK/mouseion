#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Gemini CLI static check (never a real model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl] [--model kit.glm-5.3-flash]

Copied from the Codex check (harnesses/codex/0.162.1/checks/kit_stub.py) with one addition: a request that names
another model (Gemini CLI's side calls: `gemini-3-flash-preview`, `gemini-3.1-pro-preview-customtools`) is answered
as KIT answers an unknown model, HTTP 400 `{"detail":"Model not found"}` (seen in OpenCode's rec1, 2026-11-26), and
does not use up a scripted reply. The n-th request for the run's model gets the n-th reply of the scenario's
`replies`, streamed in KIT's shape (`data:` chunks: a role chunk, `reasoning_content` deltas, `content` deltas, tool
call deltas with id and name first, the finish chunk, a usage chunk, `[DONE]`). A reply:

    {"reasoning": "...", "content": "...", "calls": [{"id": "call_x", "name": "run_shell_command", "arguments": "{...}"}],
     "finish": "tool_calls" | "stop" | "length",  "usage": {"prompt_tokens": n, "completion_tokens": n},
     "status": 500, "error": "text"            # an HTTP error instead of a stream
     "cut": true                                # the stream ends without a finish reason (no [DONE])
     "pieces": 3,                               # split each text into this many deltas (default 2)
     "deltas": [["reasoning", "a"], ["content", "b"], {"call": 0, "id": "call_x", "name": "n", "arguments": "{"}]}

The recording proxy (proxy/recorder.py, a test instance) sits between Gemini CLI and this stub, so what Gemini CLI
receives is the proxy's own generateContent translation. Stdlib only; listens on loopback only.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0, "all": 0}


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

    def _json(self, status: int, obj: dict) -> None:
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        cfg = self.server.cfg
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        model = req.get("model", "")
        known = model == cfg["model"]
        with LOCK:
            k = STATE["all"]
            STATE["all"] += 1
            i = STATE["n"] if known else -1
            if known:
                STATE["n"] += 1
        if cfg["log"]:
            with LOCK, open(cfg["log"], "a") as f:
                f.write(json.dumps({"k": k, "n": i, "path": self.path, "body": body.decode()}, ensure_ascii=False) + "\n")
        if not known:  # KIT on a model it doesn't serve (OpenCode rec1: 400 {"detail":"Model not found"})
            return self._json(400, {"detail": "Model not found"})
        replies = cfg["replies"]
        r = replies[i] if i < len(replies) else {"content": "(the script has no more replies)", "finish": "stop"}
        if "status" in r:
            return self._json(r["status"], {"error": {"message": r.get("error", "scripted error"), "type": "server_error",
                                                       "code": r["status"]}})
        cid = f"chatcmpl-stub-{i}"
        pieces = r.get("pieces", 2)
        out = [chunk(cid, model, {"role": "assistant", "content": ""})]
        if "deltas" in r:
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
        for j, c in enumerate(r.get("calls", [])):
            out.append(chunk(cid, model, {"tool_calls": [{"index": j, "id": c["id"], "type": "function",
                                                          "function": {"name": c["name"], "arguments": ""}}]}))
            for p in split(c.get("arguments", ""), pieces):
                out.append(chunk(cid, model, {"tool_calls": [{"function": {"arguments": p}, "type": "function", "index": j}]}))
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
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()
        if r.get("cut"):
            self.close_connection = True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    ap.add_argument("--model", default="kit.glm-5.3-flash")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        print("loopback only", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": json.load(open(a.script))["replies"], "log": a.log, "model": a.model}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
