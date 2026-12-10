"""Scripted recording stub on 127.0.0.1 (Chat Completions SSE). Never contacts anything.

Every request is appended to OUT (JSONL, same format as stub.py). Model POSTs (path contains 'completions') are
answered from a script (JSON list). Each entry: {"match": optional substring of the body, "reply": {...}} or
{"hold": true} or {"error": [status, message]}. An entry with "match" is used only for a body containing it (and
may repeat if "repeat": true); entries without "match" are consumed in order by bodies no match-entry took. When
nothing applies, the request is held open (no reply ever). GETs: 404 (or --models-json for */models).

reply: {"reasoning": str, "content": str, "tool_calls": [{"id","name","arguments"(str)}], "finish": str,
        "usage": {"prompt_tokens","completion_tokens","total_tokens"}, "model": str, "id": str}
"""
import argparse, base64, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--script", default=None)
ap.add_argument("--models-json", default=None)
args = ap.parse_args()
lock = threading.Lock()
seq = [0]
script = json.load(open(args.script)) if args.script else []
for e in script:
    e["_used"] = False


def sse_frames(rep):
    rid = rep.get("id", "chatcmpl-stub")
    model = rep.get("model", "kit.glm-5.3-flash")
    created = 1795658400
    def chunk(delta, finish=None, usage=None):
        d = {"id": rid, "object": "chat.completion.chunk", "created": created, "model": model,
             "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        if usage is not None:
            d["usage"] = usage
        return d
    out = [chunk({"role": "assistant", "content": ""})]
    if rep.get("reasoning"):
        r = rep["reasoning"]
        for part in [r[: len(r) // 2], r[len(r) // 2:]]:
            if part:
                out.append(chunk({"reasoning_content": part}))
    if rep.get("content"):
        c = rep["content"]
        for part in [c[: len(c) // 2], c[len(c) // 2:]]:
            if part:
                out.append(chunk({"content": part}))
    for i, tc in enumerate(rep.get("tool_calls", [])):
        a = tc["arguments"]
        out.append(chunk({"tool_calls": [{"index": i, "id": tc["id"], "type": "function",
                                          "function": {"name": tc["name"], "arguments": ""}}]}))
        for part in [a[: len(a) // 2], a[len(a) // 2:]]:
            if part:
                out.append(chunk({"tool_calls": [{"index": i, "function": {"arguments": part}}]}))
    fin = rep.get("finish", "tool_calls" if rep.get("tool_calls") else "stop")
    out.append(chunk({}, fin))
    usage = rep.get("usage", {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050})
    u = {"id": rid, "object": "chat.completion.chunk", "created": created, "model": model, "choices": [], "usage": usage}
    out.append(u)
    return out


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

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

    def _rec(self, body, note=None):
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
            if note:
                rec["note"] = note
            with open(args.out, "a") as f:
                f.write(json.dumps(rec) + "\n")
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

    def _pick(self, text):
        with lock:
            for e in script:
                if "match" in e and e["match"] in text and (e.get("repeat") or not e["_used"]):
                    e["_used"] = True; return e
            for e in script:
                if "match" not in e and not e["_used"]:
                    e["_used"] = True; return e
        return None

    def do_POST(self):
        body = self._body()
        text = body.decode("utf-8", "replace")
        if "completions" not in self.path:
            self._rec(body); self._send(404, {"error": {"message": "not found (stub)"}}); return
        e = self._pick(text)
        self._rec(body, note=(e.get("label") if e else "held"))
        if e is None or e.get("hold"):
            while True:
                time.sleep(3600)
        if "error" in e:
            st, msg = e["error"]; self._send(st, {"error": {"message": msg, "code": st}}); return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        def w(s):
            b = s.encode()
            self.wfile.write(b"%x\r\n" % len(b) + b + b"\r\n"); self.wfile.flush()
        for fr in sse_frames(e["reply"]):
            w("data: " + json.dumps(fr) + "\n\n")
        w("data: [DONE]\n\n")
        self.wfile.write(b"0\r\n\r\n"); self.wfile.flush()

    do_PUT = do_POST


srv = ThreadingHTTPServer(("127.0.0.1", args.port), H)
srv.daemon_threads = True
print("stub listening", args.port, flush=True)
srv.serve_forever()
