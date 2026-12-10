"""Scripted Chat Completions server that logs every request raw (capture for Mouseion's Prospero research).
Script: JSON list of replies; each {"reasoning": str, "content": str, "calls": [[name, argstr], ...]}.
Each POST .../chat/completions takes the next reply. Logs to LOG as JSONL: each request's method, path, headers, body (base64) and, for chat requests,
the answer's bytes ("resp"). Used by checks/pc/capture.sh; never talks to anything but the one client."""
import base64, json, sys, http.server, threading, itertools
PORT, SCRIPT, LOG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
replies = json.load(open(SCRIPT)); idx = itertools.count(); lock = threading.Lock()
def log(rec):
    with lock, open(LOG, "a") as f: f.write(json.dumps(rec) + "\n")
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n: return self.rfile.read(n)
        if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
            out = b""
            while True:
                size = int(self.rfile.readline().strip(), 16)
                if not size: self.rfile.readline(); break
                out += self.rfile.read(size); self.rfile.readline()
            return out
        return b""
    def handle_one(self, method):
        body = self._body()
        rec = {"method": method, "path": self.path, "headers": list(self.headers.items()),
               "body_b64": base64.b64encode(body).decode()}
        if method == "POST" and self.path.endswith("/chat/completions"):
            i = next(idx); rec["seq"] = i
            r = replies[i] if i < len(replies) else {"content": "Done."}
            rec["resp"] = self.stream(i, r); log(rec); return
        log(rec)
        if self.path.endswith("/models"):
            data = json.dumps({"object": "list", "data": [{"id": "z-ai/glm-5.3-flash", "object": "model", "context_length": 202752}]}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data); return
        data = b'{"error":"not found"}'
        self.send_response(404); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def stream(self, i, r):
        self.send_response(200); self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
        sent = []
        def ev(obj):
            d = ("data: " + json.dumps(obj) + "\n\n").encode(); sent.append(d)
            self.wfile.write(b"%x\r\n%s\r\n" % (len(d), d)); self.wfile.flush()
        base = {"id": f"gen-{i}", "object": "chat.completion.chunk", "created": 1765400000, "model": "z-ai/glm-5.3-flash", "provider": "Fake"}
        if r.get("reasoning"):
            ev({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": "", "reasoning": r["reasoning"],
                 "reasoning_details": [{"type": "reasoning.text", "text": r["reasoning"], "format": "unknown", "index": 0}]}, "finish_reason": None}]})
        if r.get("content"):
            ev({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": r["content"]}, "finish_reason": None}]})
        for k, (name, args) in enumerate(r.get("calls", [])):
            ev({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": None, "tool_calls": [
                {"index": k, "id": f"call_{i}_{k}", "type": "function", "function": {"name": name, "arguments": args}}]}, "finish_reason": None}]})
        fin = r.get("finish") or ("tool_calls" if r.get("calls") else "stop")
        ev({**base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}, "finish_reason": fin, "native_finish_reason": fin}]})
        ev({**base, "choices": [], "usage": {"prompt_tokens": 1000 + i, "completion_tokens": 50, "total_tokens": 1050 + i, "cost": 0.0001}})
        d = b"data: [DONE]\n\n"; sent.append(d); self.wfile.write(b"%x\r\n%s\r\n" % (len(d), d)); self.wfile.write(b"0\r\n\r\n"); self.wfile.flush()
        return b"".join(sent).decode()
    def do_GET(self): self.handle_one("GET")
    def do_POST(self): self.handle_one("POST")
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
