"""The key forwarder for DB-GPT's sandbox: Vanna's keyfwd.py (runs/2026-12-10-vanna-rec1/; decision 34's pattern, AIDE's
forwarder with the default ports and streamed answers changed) unchanged but for this docstring: the only way out of the
trial network. DB-GPT's webserver, which runs the model's SQL and Python, stands where Vanna stood below.

    MOUSEION_PROXY_KEY=… python -I keyfwd.py [--listen 0.0.0.0:8789] [--upstream 192.0.2.1:8789]

Vanna runs the SQL the model writes (sqlite3, in its own process), so its container sits on an internal Docker network
with no route out and no proxy key (`OPENAI_API_KEY` there is a placeholder). This forwarder is the one other member of that network
(alias `proxy`); it is also on Docker's default bridge, so it reaches the recording proxy. It forwards every request
to the recording proxy and nowhere else:

- method, path and body byte for byte; the request headers in their order and spelling, except `Authorization`
  (replaced by `Bearer <proxy key>`) and `Host` (set to the upstream's, so the recording shows what a direct
  connection would); no header is added;
- the proxy's status, headers and body back; an answer without a length (Vanna's streams) goes on chunked as it
  comes, and when it breaks off upstream the forwarder breaks off too (no last chunk), so Vanna sees the same broken
  stream it would see directly (the SDK doesn't send a request again whose answer began; a buffered answer would turn
  the break into a connection error before the headers, which it does send again).

Stdlib only, so it runs in the trial image (record-vanna.sh mounts it read-only).
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer", "upgrade"}


def make_handler(upstream: tuple[str, int], key: str, timeout: float):
    class Fwd(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # one line per request on stderr, no headers (no key anywhere)
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

        def _forward(self):
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                return self._reply(411, b'{"error":{"message":"keyfwd: chunked request bodies are not supported"}}')
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            conn = http.client.HTTPConnection(upstream[0], upstream[1], timeout=timeout)
            try:
                conn.putrequest(self.command, self.path, skip_host=True, skip_accept_encoding=True)
                for name, value in self.headers.items():
                    low = name.lower()
                    if low == "authorization":
                        conn.putheader(name, f"Bearer {key}")
                    elif low == "host":
                        conn.putheader(name, f"{upstream[0]}:{upstream[1]}")
                    else:
                        conn.putheader(name, value)
                if "authorization" not in {k.lower() for k in self.headers.keys()}:
                    conn.putheader("Authorization", f"Bearer {key}")
                conn.endheaders(body)
                r = conn.getresponse()
                if r.getheader("Content-Length") is None and self.command != "HEAD":
                    return self._stream(r)
                data = r.read()
                self.send_response_only(r.status, r.reason)
                for name, value in r.getheaders():
                    if name.lower() not in HOP and name.lower() != "content-length":
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
            except OSError as e:
                self._reply(502, json.dumps({"error": {"message": f"keyfwd: upstream {type(e).__name__}"}}).encode())
            finally:
                conn.close()

        def _stream(self, r):
            self.send_response_only(r.status, r.reason)
            for name, value in r.getheaders():
                if name.lower() not in HOP and name.lower() != "content-length":
                    self.send_header(name, value)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                while True:
                    piece = r.read1(65536)
                    if not piece:
                        break
                    self.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
                    self.wfile.flush()
            except Exception:  # noqa: BLE001  the upstream broke off: so does this answer
                self.close_connection = True
                return
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()

        def _reply(self, status: int, body: bytes):
            self.send_response_only(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _forward

    return Fwd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default="0.0.0.0:8789")
    ap.add_argument("--upstream", default="192.0.2.1:8789")
    ap.add_argument("--timeout", type=float, default=1800)
    a = ap.parse_args()
    key = os.environ.pop("MOUSEION_PROXY_KEY", "")
    if not key:
        print("keyfwd: no MOUSEION_PROXY_KEY", file=sys.stderr)
        return 2
    host, port = a.listen.rsplit(":", 1)
    uh, up = a.upstream.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), make_handler((uh, int(up)), key, a.timeout))
    srv.daemon_threads = True
    print(f"keyfwd: {a.listen} -> {a.upstream}", file=sys.stderr, flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
