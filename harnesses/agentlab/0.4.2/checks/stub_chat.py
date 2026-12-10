"""A scripted, unstreamed Chat Completions endpoint for the static check on the gaming PC (never a real model).

    python3 -I stub_chat.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Answers the n-th `POST …/chat/completions` with the n-th reply of the scenario's `replies` as one chat.completion
object (AgentLab doesn't stream). A reply:

    {"content": "...", "reasoning": "..."}     the message (reasoning as OpenRouter's `reasoning` member)
    {"click": "Click Me!"}                     an <action> clicking the element the request's AXTree lists as
                                               `[<bid>] button 'Click Me!'` (or any role with that name)
    {"status": 500, "error": "text"}           an HTTP error instead
    {"null_content": true}                     a message whose content is null

Stdlib only; listens on loopback only.
"""
from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        with LOCK:
            k = STATE["n"]
            STATE["n"] += 1
        replies = self.server.script["replies"]  # type: ignore[attr-defined]
        r = replies[k] if k < len(replies) else {"content": "<action>\nnoop()\n</action>"}
        if self.server.log:  # type: ignore[attr-defined]
            with open(self.server.log, "a", encoding="utf-8") as f:  # type: ignore[attr-defined]
                f.write(json.dumps({"n": k, "path": self.path, "body": body.decode("utf-8")}, ensure_ascii=False) + "\n")
        if "status" in r:
            out = json.dumps({"error": {"message": r.get("error", "stub error"), "type": "server_error"}}).encode()
            self.send_response(r["status"])
        else:
            content = r.get("content")
            if "click" in r:
                req = json.loads(body)
                text = "\n".join(p["text"] for p in req["messages"][1]["content"])
                m = re.search(r"\[([^\]]+)\] \w+ " + re.escape(repr(r["click"])), text)
                content = f"<think>\nThe button.\n</think>\n<action>\nclick({json.dumps(m.group(1) if m else 'none')})\n</action>"
            msg = {"role": "assistant", "content": None if r.get("null_content") else content}
            if r.get("reasoning"):
                msg["reasoning"] = r["reasoning"]
            out = json.dumps({"id": f"gen-stub-{k}", "object": "chat.completion", "created": 1795592368,
                              "model": "z-ai/glm-5.3-flash", "provider": "Stub",
                              "choices": [{"index": 0, "finish_reason": "stop", "native_finish_reason": "stop",
                                           "logprobs": None, "message": msg}],
                              "usage": {"prompt_tokens": 100 + k, "completion_tokens": 10, "total_tokens": 110 + k}},
                             ensure_ascii=False).encode()
            self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):  # noqa: D401
        pass


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--listen", required=True)
    p.add_argument("--script", required=True)
    p.add_argument("--log")
    o = p.parse_args()
    host, port = o.listen.rsplit(":", 1)
    if host not in ("127.0.0.1", "localhost"):
        raise SystemExit("loopback only")
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.script = json.load(open(o.script, encoding="utf-8"))  # type: ignore[attr-defined]
    srv.log = o.log  # type: ignore[attr-defined]
    srv.serve_forever()


if __name__ == "__main__":
    main()
