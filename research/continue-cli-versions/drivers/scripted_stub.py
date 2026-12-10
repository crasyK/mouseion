# PRIVATE STUDY ONLY - never publish or quote these harnesses' prompts outside this local repo (proprietary harnesses).
"""Scripted Chat Completions stub on 127.0.0.1 (a stand-in for plan-automation §3 step 3's scripted model).

Records every request like stub.py (seq, t, method, path, request line, headers in order, body). Model requests
(POST to a path containing completions/responses/messages) are answered from a script:

  [{"match": "SUBSTR" | null, "not": "SUBSTR" | null, "reply": {...}}, ...]

Each request takes the first unused entry whose `match` occurs in the body (null matches anything) and whose `not`
does not. `reply` is {"content": str?, "reasoning_content": str?, "tool_calls": [{"id","name","arguments"}]?,
"finish_reason": str?, "model": str?, "status": int?, "error": str?, "usage": {...}?}. A request with no entry left
is held open (never answered). Streaming requests get SSE chunks; others one chat.completion JSON object.
GET */models is answered from --models-json if given, else 404. Nothing here runs a command.
"""
import argparse, base64, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--out", required=True)
ap.add_argument("--script", required=True)
ap.add_argument("--models-json", default=None)
args = ap.parse_args()
script = json.load(open(args.script))
used = [False] * len(script)
lock = threading.Lock()
seq = [0]


def pick(text):
    with lock:
        for i, e in enumerate(script):
            if used[i]:
                continue
            if e.get("match") is not None and e["match"] not in text:
                continue
            if e.get("not") is not None and e["not"] in text:
                continue
            used[i] = True
            return i, e["reply"]
    return None, None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _body(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            out = b""
            while True:
                n = int(self.rfile.readline().strip().split(b";")[0], 16)
                if n == 0:
                    self.rfile.readline()
                    break
                out += self.rfile.read(n)
                self.rfile.readline()
            return out
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _rec(self, body, extra=None):
        with lock:
            seq[0] += 1
            rec = {"seq": seq[0], "t": time.time(), "method": self.command, "path": self.path,
                   "request_line": self.raw_requestline.decode("latin-1").rstrip("\r\n"),
                   "headers": [[k, v] for k, v in self.headers.items()],
                   "body_len": len(body), "body_b64": base64.b64encode(body).decode()}
            try:
                rec["body_text"] = body.decode("utf-8")
            except UnicodeDecodeError:
                pass
            if extra:
                rec.update(extra)
            with open(args.out, "a") as f:
                f.write(json.dumps(rec) + "\n")

    def _json(self, st, obj):
        b = json.dumps(obj).encode()
        self.send_response(st)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._rec(b"")
        if args.models_json and self.path.split("?")[0].rstrip("/").endswith("/models"):
            b = open(args.models_json, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        self._json(404, {"error": {"message": "not found (stub)"}})

    def do_HEAD(self):
        self._rec(b"")
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        body = self._body()
        text = body.decode("utf-8", "replace")
        if not any(k in self.path for k in ("completions", "responses", "messages")):
            self._rec(body)
            self._json(404, {"error": {"message": "not found (stub)"}})
            return
        i, rep = pick(text)
        self._rec(body, {"script_entry": i})
        if rep is None:
            while True:
                time.sleep(3600)
        if rep.get("status"):
            self._json(rep["status"], {"error": {"message": rep.get("error", "stub error"), "code": rep["status"]}})
            return
        try:
            req = json.loads(text)
        except Exception:
            req = {}
        model = rep.get("model", req.get("model", "stub-model"))
        calls = rep.get("tool_calls") or []
        finish = rep.get("finish_reason", "tool_calls" if calls else "stop")
        usage = rep.get("usage", {"prompt_tokens": 1000, "completion_tokens": 20, "total_tokens": 1020})
        cid = "chatcmpl-stub%04d" % (i or 0)
        created = 1764000000
        if req.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            def ev(delta, fr=None, use=None):
                ch = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                      "choices": [{"index": 0, "delta": delta, "finish_reason": fr}]}
                if use is not None:
                    ch = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
                          "choices": [], "usage": use}
                self.wfile.write(b"data: " + json.dumps(ch).encode() + b"\n\n")
                self.wfile.flush()

            ev({"role": "assistant", "content": ""})
            if rep.get("reasoning_content"):
                ev({"reasoning_content": rep["reasoning_content"]})
            if rep.get("content"):
                ev({"content": rep["content"]})
            for k, c in enumerate(calls):
                ev({"tool_calls": [{"index": k, "id": c["id"], "type": "function",
                                    "function": {"name": c["name"], "arguments": ""}}]})
                ev({"tool_calls": [{"index": k, "function": {"arguments": c["arguments"]}}]})
            ev({}, finish)
            ev(None, use=usage)
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            self.close_connection = True
        else:
            msg = {"role": "assistant", "content": rep.get("content")}
            if rep.get("reasoning_content"):
                msg["reasoning_content"] = rep["reasoning_content"]
            if calls:
                msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                      "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]
            self._json(200, {"id": cid, "object": "chat.completion", "created": created, "model": model,
                             "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})

    do_PUT = do_POST


srv = ThreadingHTTPServer((args.host, args.port), H)
srv.daemon_threads = True
print("stub listening", args.port, flush=True)
srv.serve_forever()
