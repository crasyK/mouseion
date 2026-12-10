"""Local TLS recorder (round 7): records method, path, headers, body of anything redirected to it; answers 404 JSON."""
import argparse, base64, json, ssl, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, required=True); ap.add_argument("--out", required=True)
ap.add_argument("--cert", required=True); ap.add_argument("--key", required=True); a = ap.parse_args()
lock = threading.Lock()
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0); b = self.rfile.read(n) if n else b""
        with lock, open(a.out, "a") as f:
            f.write(json.dumps({"t": time.time(), "method": self.command, "path": self.path, "headers": list(self.headers.items()),
                                "body_b64": base64.b64encode(b).decode()}) + "\n")
        out = b'{"code":404,"msg":"not found (local recorder)"}'
        self.send_response(404); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
    do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = _do
    def log_message(self, *x): pass
s = ThreadingHTTPServer(("127.0.0.1", a.port), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(a.cert, a.key)
s.socket = ctx.wrap_socket(s.socket, server_side=True)
print("ready", flush=True); s.serve_forever()
