#!/usr/bin/env python3
"""A scripted stand-in for KIT's Chat Completions endpoint, for the SWE-agent 3ea751c static check (never a real
model). SWE-agent sends unstreamed requests, so the stub answers with one JSON body in the shape KIT's vLLM gives
(mini-swe-agent's and Hermes's recordings): `choices[0]` with its `provider_specific_fields`, a message with
`reasoning_content` beside `content`, `provider_specific_fields: {"reasoning": …}` and `refusal: null`, `usage`.

    kit_stub.py --listen 127.0.0.1:PORT --script scenario.json [--log requests.jsonl]

Answers the n-th `POST …/chat/completions` with the n-th item of the scenario's `replies`:

    {"content": "..." | null, "reasoning": "...", "calls": [{"id": "...", "name": "bash", "arguments": "{...}",
     ...extra keys of the call}], "finish": "tool_calls" | "stop" | "length"}
    {"message": {...}}                       # a message exactly as given (other reasoning keys, <think>, ...)
    {"status": 500, "error": "text"}         # an HTTP error instead of a completion

Stdlib only; loopback only.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOCK = threading.Lock()
STATE = {"n": 0}


def message_of(r: dict) -> dict:
    if "message" in r:
        return r["message"]
    m = {"content": r.get("content"), "role": "assistant"}
    calls = r.get("calls") or []
    if calls:
        tcs = []
        for c in calls:
            tc = {"id": c["id"], "function": {"arguments": c["arguments"], "name": c["name"]}, "type": "function"}
            tc.update({k: v for k, v in c.items() if k not in ("id", "name", "arguments")})
            tcs.append(tc)
        m["tool_calls"] = tcs
    if "reasoning" in r:
        m["reasoning_content"] = r["reasoning"]
    m["provider_specific_fields"] = {"reasoning": r.get("reasoning")}
    m["refusal"] = None
    return m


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

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n)
        with LOCK:
            i = STATE["n"]
            STATE["n"] += 1
        cfg = self.server.cfg
        if cfg["log"]:
            with LOCK, open(cfg["log"], "a") as f:
                f.write(json.dumps({"n": i, "path": self.path, "body": body.decode()}, ensure_ascii=False) + "\n")
        replies = cfg["replies"]
        r = replies[i] if i < len(replies) else {"status": 500, "error": "the script has no more replies"}
        if "status" in r:
            self._send(r["status"], {"error": {"message": r.get("error", "scripted error"),
                                               "type": r.get("type", "BadRequestError"), "code": r["status"]}})
            return
        msg = message_of(r)
        finish = r.get("finish") or ("tool_calls" if msg.get("tool_calls") else "stop")
        self._send(200, {
            "id": f"chatcmpl-stub-{i}", "created": 1795634855, "model": "kit.glm-5.3-flash",
            "object": "chat.completion", "system_fingerprint": "vllm-0.1.dev21836+g6d66eed35-tp4-85a30f03",
            "choices": [{"finish_reason": finish, "index": 0, "message": msg,
                         "provider_specific_fields": {"stop_reason": None, "routed_experts": None, "token_ids": None},
                         "logprobs": None}],
            "usage": {"completion_tokens": 87, "prompt_tokens": 1274 + 100 * i, "total_tokens": 1361 + 100 * i,
                      "completion_tokens_details": {"reasoning_tokens": 13},
                      "prompt_tokens_details": {"cached_tokens": 954, "created_cache_tokens": 0}}})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--log")
    o = ap.parse_args()
    host, port = o.listen.rsplit(":", 1)
    srv = ThreadingHTTPServer((host, int(port)), Handler)
    srv.cfg = {"replies": json.load(open(o.script))["replies"], "log": o.log}
    srv.serve_forever()


if __name__ == "__main__":
    main()
