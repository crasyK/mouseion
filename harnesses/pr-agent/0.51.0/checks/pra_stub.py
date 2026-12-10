"""A scripted stand-in for the model endpoint, for PR-Agent's static checks (never a real model).

    python3 -I checks/pra_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Answers the n-th `POST …/chat/completions` with the n-th entry of the scenario's `replies`: a whole
`chat.completion` object when the request has no `"stream": true` (PR-Agent's LiteLLM call), else the lib's
streamed shape (mouseion_lib.kit_stub). A reply: {"content", "reasoning", "finish", "usage", "status", "error"}.
Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, status: int, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._send(404, {"error": {"message": "not found"}})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        with LOCK:
            i = STATE["n"]
            STATE["n"] += 1
        cfg = self.server.cfg
        if cfg["log"]:
            with LOCK, open(cfg["log"], "a") as f:
                f.write(json.dumps({"n": i, "path": self.path, "body": body.decode()}, ensure_ascii=False) + "\n")
        replies = cfg["replies"]
        r = replies[i] if i < len(replies) else {"content": "(the script has no more replies)"}
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        if "status" in r:
            self._send(r["status"], {"error": {"message": r.get("error", "scripted error"), "type": "server_error",
                                               "code": r["status"]}})
            return
        msg = {"role": "assistant", "content": r.get("content", "")}
        if r.get("reasoning") is not None:
            msg["reasoning_content"] = r["reasoning"]
        usage = r.get("usage", {"prompt_tokens": 1000 + i, "completion_tokens": 100, "total_tokens": 1100 + i})
        self._send(200, {"id": f"chatcmpl-stub{i}", "object": "chat.completion", "created": 1795592368 + i,
                         "model": req.get("model", "z-ai/glm-5.3-flash"),
                         "choices": [{"index": 0, "message": msg, "finish_reason": r.get("finish", "stop")}],
                         "usage": usage})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": json.load(open(a.script))["replies"], "log": a.log}
    srv.serve_forever()


if __name__ == "__main__":
    main()
