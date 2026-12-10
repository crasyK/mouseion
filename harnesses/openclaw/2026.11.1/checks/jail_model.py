"""Scripted model behind Mouseion's own recording proxy, for OpenClaw's offline static check.

    python3 -I checks/jail_model.py --sock <unix socket> --scenario <scenario.json> --out <dir> --key-file <file>

Two parts in one process, nothing but loopback and one Unix socket:

- **The recorder** (`proxy/recorder.py`, imported unchanged) serves its `Handler` on a Unix socket. OpenClaw runs under
  `nonet` (every non-Unix socket refused) and `checks/oc-driver.mjs` redirects its connections to the proxy's address
  (192.0.2.1:8788) to this socket, so the recording is written by the same code, in the same format, as a real
  trial's (`recordings/<id>.jsonl`, `url_path`, headers without keys, the response bytes as the client got them).
- **The scripted model** is the recorder's upstream, on 127.0.0.1 (a random port): each `POST …/chat/completions`
  gets the scenario's next reply as KIT streams it (the chunk shapes of a real KIT recording: a role chunk, deltas,
  a finish chunk, a usage chunk with `system_fingerprint`, `[DONE]`, events separated by two blank lines), or an
  HTTP error; `POST …/embeddings` gets what KIT answers for `text-embedding-3-small` (500, text/plain
  `Internal Server Error`; proxy/README.md, checked 2026-11-26). Anything else: 404.

A reply in the scenario: `{"reasoning": [...], "content": [...], "calls": [{"id", "name", "args": str | [str]}],
"finish": "stop" | "tool_calls" | "length" | null, "usage": {...}, "done": bool}` or `{"deltas": [...]}` for exact
deltas, or `{"status": 500, "body": "...", "ctype": "..."}` for an error. Stops on SIGTERM.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import signal
import socketserver
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[4]  # mouseion/
spec = importlib.util.spec_from_file_location("mouseion_recorder", next(p for p in Path(__file__).resolve().parents if (p / "tools" / "verify.py").is_file()) / "proxy" / "recorder.py")
recorder = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(recorder)

MODEL = "kit.glm-5.3-flash"
FINGERPRINT = "vllm-0.1.dev21836+g6d66eed35-tp4-85a30f03"
CREATED = 1795700000


def sse(reply: dict, n: int) -> bytes:
    cid = f"chatcmpl-mouseion-{n:04d}"
    model = reply.get("model", MODEL)

    def ev(obj: dict) -> str:
        return "data: " + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n\n\n"

    out = ev({"id": cid, "object": "chat.completion.chunk", "created": CREATED, "model": model,
              "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]})
    deltas = reply.get("deltas")
    if deltas is None:
        deltas = [{"reasoning_content": r} for r in reply.get("reasoning", [])]
        deltas += [{"content": c} for c in reply.get("content", [])]
        for index, call in enumerate(reply.get("calls", [])):
            parts = call["args"] if isinstance(call["args"], list) else [call["args"]]
            for i, p in enumerate(parts):
                tc = ({"id": call["id"], "function": {"arguments": p, "name": call["name"]}, "type": "function", "index": index}
                      if i == 0 else {"function": {"arguments": p}, "type": "function", "index": index})
                deltas.append({"tool_calls": [tc]})
    for d in deltas:
        out += ev({"id": cid, "created": CREATED, "model": model, "object": "chat.completion.chunk",
                   "choices": [{"index": 0, "delta": d}]})
    finish = reply.get("finish", "tool_calls" if reply.get("calls") else "stop")
    if finish is not None:
        out += ev({"id": cid, "object": "chat.completion.chunk", "created": CREATED, "model": model,
                   "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    if reply.get("usage", True) is not False:
        u = reply.get("usage") or {"completion_tokens": 50, "prompt_tokens": 20000}
        usage = {"completion_tokens": u["completion_tokens"], "prompt_tokens": u["prompt_tokens"],
                 "total_tokens": u["completion_tokens"] + u["prompt_tokens"],
                 "completion_tokens_details": {"reasoning_tokens": u.get("reasoning_tokens", 0)},
                 "prompt_tokens_details": {"cached_tokens": u.get("cached_tokens", 0), "created_cache_tokens": 0}}
        out += ev({"id": cid, "created": CREATED, "model": model, "object": "chat.completion.chunk",
                   "system_fingerprint": FINGERPRINT, "choices": [], "usage": usage})
    if reply.get("done", True):
        out += "data: [DONE]\n\n\n"
    return out.encode()


class Script:
    def __init__(self, scenario: dict, log: Path):
        self.replies = scenario.get("replies", [])
        self.embeddings = scenario.get("embeddings", {"status": 500, "body": "Internal Server Error", "ctype": "text/plain; charset=utf-8"})
        self.next = 0
        self.lock = threading.Lock()
        self.log = log

    def note(self, rec: dict) -> None:
        with self.lock, self.log.open("a") as f:
            f.write(json.dumps(rec) + "\n")


class Stub(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    script: Script

    def log_message(self, fmt, *args):  # the recording is the log
        pass

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        self._body()
        s = self.script
        if self.path.endswith("/chat/completions"):
            with s.lock:
                n = s.next
                s.next += 1
            reply = s.replies[n] if n < len(s.replies) else None
            s.note({"kind": "model", "n": n, "scripted": reply is not None})
            if reply is None:
                return self._send(400, b'{"error":{"message":"mouseion stub: the scenario has no more replies","type":"invalid_request_error"}}', "application/json")
            if reply.get("status", 200) != 200:
                return self._send(reply["status"], reply.get("body", "").encode(), reply.get("ctype", "application/json"))
            return self._send(200, sse(reply, n), "text/event-stream; charset=utf-8")
        if self.path.endswith("/embeddings"):
            e = s.embeddings
            s.note({"kind": "embeddings"})
            return self._send(e["status"], e["body"].encode(), e["ctype"])
        s.note({"kind": "other", "path": self.path})
        self._send(404, b'{"detail":"Not Found"}', "application/json")

    do_GET = do_POST


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class UnixHandler(recorder.Handler):
    def setup(self):
        super().setup()
        self.client_address = ("unix", 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sock", required=True)
    ap.add_argument("--scenario", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--key-file", required=True, type=Path)
    a = ap.parse_args()
    scenario = json.loads(a.scenario.read_text())
    a.out.mkdir(parents=True, exist_ok=True)
    Stub.script = Script(scenario, a.out / "stub.jsonl")
    stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    stub.daemon_threads = True
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    cfg = {
        "upstream": urlsplit(f"http://127.0.0.1:{stub.server_address[1]}/api/v1"),
        "upstream_key": "stub-upstream-key-not-secret",
        "client_key": a.key_file.read_text().strip(),
        "recorder": recorder.Recorder(a.out),
        "timeout": 60.0,
    }
    sock = "\0" + a.sock[1:] if a.sock.startswith("@") else a.sock  # "@name": an abstract socket (no path limit)
    if not sock.startswith("\0") and os.path.exists(sock):
        os.unlink(sock)
    srv = UnixHTTPServer(sock, UnixHandler)
    srv.cfg = cfg  # type: ignore[attr-defined]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"jail model: {a.sock} -> 127.0.0.1:{stub.server_address[1]}", file=sys.stderr, flush=True)
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    while not stop.wait(0.5):
        pass
    srv.shutdown()
    srv.server_close()
    cfg["recorder"].flush_inflight("jail model stopped before the answer ended")
    stub.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
