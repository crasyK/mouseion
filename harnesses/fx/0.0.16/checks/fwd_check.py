#!/usr/bin/env python3
"""The recording run's forwarder (runs/2026-11-27-fx-rec1/mouseion-fwd) is byte-transparent: what a client sends
arrives unchanged, and what the server answers comes back unchanged, on loopback.

    python3 -I fwd_check.py <mouseion-fwd binary> <scratch dir>

Three exchanges through the forwarder to a local sink: (1) fx's pattern: an HTTP/1.1 request with fx's headers
(`host: 127.0.0.1:8788`, `connection: close`, content-length) and a 300 KB body holding every byte value, the sink
answering a chunked event stream and closing; (2) a client that half-closes after its request (the sink sees EOF, as
the proxy would see a hang-up); (3) a client that hangs up mid-answer. Prints one line per exchange; exit 0 when the
bytes match both ways and the forwarder's log has one line per connection and no content.
"""
from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def recv_all(c: socket.socket, n: int | None = None) -> bytes:
    out = b""
    while n is None or len(out) < n:
        b = c.recv(65536)
        if not b:
            break
        out += b
    return out


class Sink:
    """Accepts connections; records each request's bytes; answers per a script."""

    def __init__(self, port: int) -> None:
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(8)
        self.got: list[bytes] = []
        self.answers: list[tuple[str, bytes]] = []  # (mode, bytes): "length" read by content-length, "eof" until EOF

    def serve(self) -> None:
        for mode, answer in self.answers:
            c, _ = self.srv.accept()
            data = b""
            if mode == "length":
                while b"\r\n\r\n" not in data:
                    data += c.recv(65536)
                head, _, body = data.partition(b"\r\n\r\n")
                n = int([l.split(b":", 1)[1] for l in head.split(b"\r\n") if l.lower().startswith(b"content-length:")][0])
                data += recv_all(c, n - len(body)) if len(body) < n else b""
            else:
                data = recv_all(c)
            self.got.append(data)
            try:
                c.sendall(answer)
            except OSError:
                pass
            c.close()


def main() -> int:
    fwd, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    pf, ps = free_port(), free_port()
    sink = Sink(ps)
    body = bytes(range(256)) * 1200  # 307,200 bytes, every byte value, invalid UTF-8 included
    head = (f"POST /r/fx-trial/v1/chat/completions HTTP/1.1\r\nhost: 127.0.0.1:8788\r\nauthorization: Bearer x\r\n"
            f"user-agent: fx/0.0.16\r\nconnection: close\r\ncontent-length: {len(body)}\r\n"
            f"content-type: application/json\r\naccept: text/event-stream\r\n\r\n").encode()
    events = b"".join(f"data: {{\"n\":{i},\"t\":\"\\u00e9 café\"}}\n\n".encode() for i in range(2000))
    answer = (b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n"
              + f"{len(events):x}\r\n".encode() + events + b"\r\n0\r\n\r\n")
    sink.answers = [("length", answer), ("eof", b"bye"), ("length", answer)]
    t = threading.Thread(target=sink.serve, daemon=True)
    t.start()
    log, pidfile = scratch / "fwd-check.log", scratch / "fwd-check.pid"
    log.unlink(missing_ok=True)
    subprocess.run([str(fwd), "--pidfile", str(pidfile), "--log", str(log), f"127.0.0.1:{pf}", f"127.0.0.1:{ps}"],
                   check=True)
    ok = True
    try:
        # 1. fx's pattern
        c = socket.create_connection(("127.0.0.1", pf))
        c.sendall(head + body)
        back = recv_all(c)
        c.close()
        r1 = sink.got and sink.got[0] == head + body and back == answer
        print(f"  1 request {len(head + body)} bytes, answer {len(answer)} bytes: "
              + ("unchanged both ways" if r1 else "CHANGED"))
        ok &= bool(r1)
        # 2. a half-close after the request
        c = socket.create_connection(("127.0.0.1", pf))
        c.sendall(b"partial request")
        c.shutdown(socket.SHUT_WR)
        back = recv_all(c)
        c.close()
        time.sleep(0.2)
        r2 = len(sink.got) > 1 and sink.got[1] == b"partial request" and back == b"bye"
        print("  2 half-close passed on (the server saw EOF): " + ("yes" if r2 else "NO"))
        ok &= bool(r2)
        # 3. a client that hangs up mid-answer
        c = socket.create_connection(("127.0.0.1", pf))
        c.sendall(head + body)
        c.recv(1000)
        c.close()
        time.sleep(0.5)
        lines = log.read_text().splitlines()
        r3 = len(lines) == 4 and all("bytes to the proxy" in l for l in lines[1:]) and "caf" not in log.read_text()
        print(f"  3 hang-up mid-answer handled; log: {len(lines)} lines, byte counts only: " + ("yes" if r3 else "NO"))
        ok &= bool(r3)
    finally:
        try:
            os.kill(int(pidfile.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
