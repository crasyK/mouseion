"""Scripted model behind Mouseion's own recording proxy, for the MiniMax Code (mcode) 0.7.10 offline static check.

    python3 -I checks/jail_model.py --port-file <file> --scenario <scenario.json> --out <dir> --key-file <file>

Two loopback servers in one process (mcode itself runs under `netjail`, which refuses every connection that isn't
loopback and every DNS query):

- **The recorder** (`proxy/recorder.py`, imported unchanged) on 127.0.0.1 (a free port, written to --port-file): mcode's
  base URL is `http://127.0.0.1:<port>/r/TRIAL/v1`, so the recording is written by the same code, in the same format,
  as a real trial's (`<out>/TRIAL.jsonl`, `url_path`, headers without keys, the response bytes as mcode got them).
  The recorder forwards mcode's token-count probe `POST …/v1/responses/input_tokens` as is (it isn't `/v1/responses`);
  the stub answers it with the scenario's `probe` (`{"status", "body"}`, default 404 `{"detail":"Not Found"}`).
- **The scripted model** is the recorder's upstream (another free port): each `POST …/chat/completions` gets the
  next reply of the scenario's queue for its kind, streamed as KIT streams (a role chunk, deltas, a finish chunk, a
  usage chunk with `system_fingerprint`, `[DONE]`, events separated by two blank lines), or an HTTP error. The kind is
  read from the request: `compaction` (the last user message starts with MiniMax's checkpoint instruction), `explore`
  (the explore sub-agent's developer prompt), else `main`.

A reply: `{"reasoning": [...], "content": [...], "calls": [{"id", "name", "args": str | [str]}], "finish": "stop" |
"tool_calls" | "length" | null, "usage": {...}, "done": bool, "delay_ms": n}` or `{"deltas": [...]}` for exact deltas,
or `{"status": 500, "body": "...", "ctype": "..."}` for an error, or `{"raw": "..."}` for an exact event stream. Stops on SIGTERM.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import signal
import sys
import threading
import time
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
COMPACT_START = "CRITICAL: Respond with TEXT ONLY."
EXPLORE_START = "Evidence-first and precise."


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


def text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def kind_of(body: dict) -> str:
    msgs = body.get("messages") or []
    first = text_of(msgs[0].get("content")) if msgs else ""
    if first.startswith(EXPLORE_START):
        return "explore"
    last = msgs[-1] if msgs else {}
    if last.get("role") == "user" and text_of(last.get("content")).startswith(COMPACT_START):
        return "compaction"
    return "main"


class Script:
    def __init__(self, scenario: dict, log: Path):
        self.queues = {"main": list(scenario.get("replies", [])), "explore": list(scenario.get("explore", [])),
                       "compaction": list(scenario.get("compaction", []))}
        self.probe = scenario.get("probe") or {"status": 404, "body": '{"detail":"Not Found"}'}
        self.n = 0
        self.lock = threading.Lock()
        self.log = log

    def next(self, kind: str):
        with self.lock:
            self.n += 1
            q = self.queues[kind]
            reply = q.pop(0) if q else None
            return self.n, reply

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
        raw = self._body()
        s = self.script
        if self.path.endswith("/chat/completions"):
            try:
                body = json.loads(raw)
            except ValueError:
                body = {}
            kind = kind_of(body)
            n, reply = s.next(kind)
            s.note({"kind": kind, "n": n, "scripted": reply is not None})
            if reply is None:
                return self._send(400, b'{"error":{"message":"mouseion stub: the scenario has no more replies","type":"invalid_request_error"}}', "application/json")
            if reply.get("delay_ms"):
                time.sleep(reply["delay_ms"] / 1000)
            if "raw" in reply:  # an exact event stream (an error frame, a frame that isn't JSON)
                return self._send(200, reply["raw"].encode(), "text/event-stream; charset=utf-8")
            if reply.get("status", 200) != 200:
                return self._send(reply["status"], reply.get("body", "").encode(), reply.get("ctype", "application/json"))
            return self._send(200, sse(reply, n), "text/event-stream; charset=utf-8")
        if self.path.endswith("/responses/input_tokens"):
            s.note({"kind": "probe", "path": self.path})
            p = s.probe
            return self._send(p.get("status", 404), p.get("body", "").encode(), p.get("ctype", "application/json"))
        s.note({"kind": "other", "path": self.path})
        self._send(404, b'{"detail":"Not Found"}', "application/json")

    do_GET = do_POST


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port-file", required=True, type=Path)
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
    srv = ThreadingHTTPServer(("127.0.0.1", 0), recorder.Handler)
    srv.daemon_threads = True
    srv.cfg = cfg  # type: ignore[attr-defined]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    a.port_file.write_text(str(srv.server_address[1]))
    print(f"jail model: 127.0.0.1:{srv.server_address[1]} -> 127.0.0.1:{stub.server_address[1]}", file=sys.stderr, flush=True)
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
