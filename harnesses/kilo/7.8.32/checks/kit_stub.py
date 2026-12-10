#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the Kilo CLI 7.8.32 static check (never a real model).

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Copied from the Grok Build entry's stub, with Kilo's request kinds. Replies are taken per kind, each kind in its own
order: `title` (system message `You are a title generator`, sent after the last main reply), `compact` (a compaction's
summary request, system `... context summarization agent`), `replies` (everything else: the main loop). A reply:

    {"reasoning": "...", "content": "...", "calls": [{"id": "call_x", "name": "bash", "arguments": "{...}"}],
     "finish": "tool_calls" | "stop" | "length" | null,  "usage": {"prompt_tokens": n, "completion_tokens": n},
     "status": 500, "error": "text"            # an HTTP error instead of a stream
     "cut": true                                # the connection drops after the chunks (no finish, no [DONE])
     "hold": true                               # never answer (until the client hangs up)
     "delay": 0.5                               # seconds before the first byte
     "pieces": 3,                               # split each text into this many deltas (default 2)
     "model": "a", "model_rest": "b"            # the chunks' `model` (first chunk / the others)
     "no_choices": true                         # only a usage chunk, no choice at all
     "deltas": [["reasoning", "a"], ["content", "b"], {"call": 0, "id": "call_x", "name": "n", "arguments": "{"},
                {"sleep": 3, "clock_back": 5}]}    # wait, then step Kilo's wall clock back (needs --clock)

Streams in KIT's shape (`data:` chunks: a role chunk, `reasoning_content` deltas, `content` deltas, tool call deltas
with id and name first, the finish chunk, a usage chunk, `[DONE]`). Mouseion's recorder (a test instance) sits
between Kilo and this stub. Stdlib only; loopback only. `--clock FILE`: the offset file of `clockstep.so` (an int64 of
milliseconds the shim adds to Kilo's wall clock); a `clock_back` delta lowers it (NOTES.md gap 16).
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
COUNT: dict[str, int] = {}

TITLE_DEFAULT = {"content": "Scripted check title"}
COMPACT_DEFAULT = {"content": "## Objective\nScripted summary of the conversation so far."}


def kind(req: dict) -> str:
    msgs = req.get("messages") or []
    first = msgs[0].get("content") if msgs and isinstance(msgs[0], dict) else ""
    first = first if isinstance(first, str) else json.dumps(first)
    if first.startswith("You are a title generator"):
        return "title"
    if "You are a context summarization agent" in first:
        return "compact"
    return "replies"


def split(text: str, n: int) -> list[str]:
    if not text:
        return []
    n = max(1, min(n, len(text)))
    k = -(-len(text) // n)
    return [text[i:i + k] for i in range(0, len(text), k)]


def step_clock(path: str | None, seconds: float) -> None:
    """Step Kilo's wall clock back: lower the offset clockstep.so reads (int64 ms, little-endian, at byte 0)."""
    if not path:
        raise SystemExit("a clock_back delta needs --clock")
    with open(path, "r+b") as f:
        now = struct.unpack("<q", f.read(8))[0]
        f.seek(0)
        f.write(struct.pack("<q", now - round(seconds * 1000)))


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

    def do_GET(self):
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
        default = {"title": TITLE_DEFAULT, "compact": COMPACT_DEFAULT}.get(
            k, {"content": "(the script has no more replies)", "finish": "stop"})
        r = replies[i] if i < len(replies) else default
        if r.get("delay"):
            time.sleep(r["delay"])
        if r.get("hold"):
            # never answer: wait until the client hangs up (or 120 s)
            self.connection.settimeout(0.2)
            end = time.time() + 120
            while time.time() < end:
                try:
                    if self.connection.recv(1) == b"":
                        break
                except (TimeoutError, OSError) as e:
                    if not isinstance(e, TimeoutError):
                        break
            self.close_connection = True
            return
        model = r.get("model", req.get("model", "kit.glm-5.3-flash"))
        rest = r.get("model_rest", model)
        if "status" in r:
            data = json.dumps({"error": {"message": r.get("error", "scripted error"), "type": "server_error",
                                         "code": r["status"]}}).encode()
            self.send_response(r["status"])
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        cid = f"chatcmpl-stub-{k}-{i}"
        pieces = r.get("pieces", 2)
        out = []
        if not r.get("no_choices"):
            out.append(chunk(cid, model, {"role": "assistant", "content": ""}))
            for d in r.get("deltas", []):
                if isinstance(d, dict) and "clock_back" in d:
                    out.append(("clock", d.get("sleep", 0), d["clock_back"]))
                    continue
                if isinstance(d, list):
                    key = "reasoning_content" if d[0] == "reasoning" else "content"
                    out.append(chunk(cid, rest, {key: d[1]}))
                else:
                    tc = {"index": d["call"]}
                    if "id" in d:
                        tc.update({"id": d["id"], "type": "function", "function": {"name": d["name"], "arguments": d.get("arguments", "")}})
                    else:
                        tc.update({"type": "function", "function": {"arguments": d.get("arguments", "")}})
                    out.append(chunk(cid, rest, {"tool_calls": [tc]}))
            for p in split(r.get("reasoning", ""), pieces):
                out.append(chunk(cid, rest, {"reasoning_content": p}))
            for p in split(r.get("content", ""), pieces):
                out.append(chunk(cid, rest, {"content": p}))
            for j, c in enumerate(r.get("calls", [])):
                out.append(chunk(cid, rest, {"tool_calls": [{"index": c.get("index", j), "id": c["id"], "type": "function",
                                                             "function": {"name": c["name"], "arguments": ""}}]}))
                for p in split(c.get("arguments", ""), c.get("pieces", pieces)):
                    out.append(chunk(cid, rest, {"tool_calls": [{"function": {"arguments": p}, "type": "function",
                                                                 "index": c.get("index", j)}]}))
        if not r.get("cut"):
            has_calls = r.get("calls") or any(isinstance(d, dict) and "call" in d for d in r.get("deltas", []))
            finish = r["finish"] if "finish" in r else ("tool_calls" if has_calls else "stop")
            if finish and not r.get("no_choices"):
                out.append(chunk(cid, rest, {}, finish))
            u = r.get("usage") or {}
            pt, ct = u.get("prompt_tokens", 1000 + 10 * i), u.get("completion_tokens", 50)
            out.append(chunk(cid, rest, None, usage={"completion_tokens": ct, "prompt_tokens": pt,
                                                     "total_tokens": u.get("total_tokens", pt + ct),
                                                     "completion_tokens_details": {"reasoning_tokens": u.get("reasoning_tokens", 10)},
                                                     "prompt_tokens_details": {"cached_tokens": 0}}))
            out.append(b"data: [DONE]\n\n")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("transfer-encoding", "chunked")
        self.end_headers()
        for b in out:
            if isinstance(b, tuple):
                time.sleep(b[1])
                step_clock(cfg["clock"], b[2])
                continue
            self.wfile.write(f"{len(b):x}\r\n".encode() + b + b"\r\n")
            self.wfile.flush()
            time.sleep(0.002)
        if r.get("cut"):
            # drop the connection without the last chunk: an incomplete chunked body
            self.close_connection = True
            return
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    ap.add_argument("--clock")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        print("loopback only", file=sys.stderr)
        return 2
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.daemon_threads = True
    srv.cfg = {"script": json.load(open(a.script)), "log": a.log, "clock": a.clock}
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
