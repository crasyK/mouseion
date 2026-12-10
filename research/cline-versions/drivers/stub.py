"""Recording stub endpoint on 127.0.0.1. Never returns a model completion.

Every request is appended to OUT (JSONL): seq, t, method, path, request line, headers in order, body (utf-8 text
and base64). GET and other non-model requests: 404 with a small JSON body. POST to a model path: by default held
open (no reply) until the driver kills the client; --error-if SUBSTR=STATUS:MESSAGE answers a matching body with
that HTTP error instead (used to provoke a harness's own fallback request, never a completion).
"""
import argparse, base64, json, threading, time, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--error-if", action="append", default=[])
ap.add_argument("--reply-if", action="append", default=[], help="SUBSTR=FILE: answer a matching non-streaming body with FILE (200, JSON); side requests only")
ap.add_argument("--models-json", default=None, help="file served for GET */models (else 404)")
args = ap.parse_args()
lock = threading.Lock()
seq = [0]
rules = []
for r in args.error_if:
    sub, rest = r.split("=", 1)
    st, msg = rest.split(":", 1)
    rules.append((sub, int(st), msg))

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def _body(self):
        te = self.headers.get("Transfer-Encoding", "")
        if "chunked" in te.lower():
            out = b""
            while True:
                line = self.rfile.readline()
                n = int(line.strip().split(b";")[0], 16)
                if n == 0:
                    self.rfile.readline(); break
                out += self.rfile.read(n); self.rfile.readline()
            return out
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""
    def _rec(self, body):
        with lock:
            seq[0] += 1
            rec = {"seq": seq[0], "t": time.time(), "method": self.command, "path": self.path,
                   "request_line": self.raw_requestline.decode("latin-1").rstrip("\r\n"),
                   "headers": [[k, v] for k, v in self.headers.items()],
                   "body_len": len(body), "body_b64": base64.b64encode(body).decode()}
            try: rec["body_text"] = body.decode("utf-8")
            except UnicodeDecodeError: pass
            with open(args.out, "a") as f: f.write(json.dumps(rec) + "\n")
            return seq[0]
    def _send(self, st, obj):
        b = json.dumps(obj).encode()
        self.send_response(st); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self._rec(b"")
        if args.models_json and self.path.rstrip("/").endswith("/models"):
            b = open(args.models_json, "rb").read()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        self._send(404, {"error": {"message": "not found (stub)"}})
    def _post(self):
        body = self._body(); self._rec(body)
        text = body.decode("utf-8", "replace")
        for r in args.reply_if:
            sub, fn = r.split("=", 1)
            if sub in text and "stream" not in self.path.lower():
                b = open(fn, "rb").read(); self.send_response(200); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        for sub, st, msg in rules:
            if sub in text:
                self._send(st, {"error": {"message": msg, "code": st}}); return
        if not any(k in self.path for k in ("completions", "responses", "messages", "generateContent", "GenerateContent", "countTokens", "embedContent")):
            self._send(404, {"error": {"message": "not found (stub)"}}); return
        while True: time.sleep(3600)   # hold: no reply ever
    do_POST = _post
    def do_PUT(self): self._post()
    def do_HEAD(self): self._rec(b""); self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers()

srv = ThreadingHTTPServer(("127.0.0.1", args.port), H)
srv.daemon_threads = True
print("stub listening", args.port, flush=True)
srv.serve_forever()
