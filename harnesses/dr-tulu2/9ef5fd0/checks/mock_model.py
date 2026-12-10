"""A scripted OpenAI-compatible model for the static check: no model, no network beyond the sandbox network.

    python -I mock_model.py --listen 0.0.0.0:8789 --log /out/mock.jsonl

Answers POST …/chat/completions in the recording proxy's shape (a non-streaming chat.completion as OpenRouter
returns it: `reasoning` and `reasoning_details` beside `content`) and writes every request (method, path, headers,
body bytes as text) and its answer to --log in the recording proxy's line format (proxy/README.md: seq, method,
url_path, req_headers, req_text, status, resp_text), so the copy's replay reads it like a recording. The script, by the
number of tool messages so far:
  0  search {"query": "BM25 ranking function k1 b parameters"}, with reasoning
  1  webterminal `browse <first Source: URL of the search result> | head -n 5` and a parallel search
  3  webterminal `browse https://example.invalid/not-in-corpus | rg -n -i bm25` (the 404 path, an asset id)
  4  webterminal `browse <same first URL> | rg -n -i "k1"` (the page cache: no second fetch)
  5  a call with arguments that aren't JSON (the parse error), and an unknown tool
  7+ the final answer (content only, reasoning only in reasoning_details)
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SEQ = itertools.count(1)


def reply(body: dict) -> dict:
    msgs = body.get("messages") or []
    tools = [m for m in msgs if m.get("role") == "tool"]
    n = len(tools)
    first_url = None
    for m in msgs:
        if m.get("role") == "tool":
            hit = re.search(r"^Source: (\S+)$", m.get("content") or "", re.M)
            if hit:
                first_url = hit.group(1)
                break
    reasoning, content, calls = f"Thinking at step {n}. Ünïcödé ✓", None, []

    def call(name: str, args, raw: str | None = None):
        calls.append({"id": f"call_{n}_{len(calls)}", "type": "function",
                      "function": {"name": name, "arguments": raw if raw is not None else json.dumps(args)}})

    if n == 0:
        call("search", {"query": "BM25 ranking function k1 b parameters"})
    elif n <= 2:
        call("webterminal", {"command": f"browse {first_url} | head -n 5"})
        call("search", {"query": "Okapi BM25 saturation"})
    elif n == 3:
        call("webterminal", {"command": "browse https://example.invalid/not-in-corpus | rg -n -i bm25"})
    elif n == 4:
        call("webterminal", {"command": f'browse {first_url} | rg -n -i "k1"'})
    elif n == 5:
        call("search", None, raw='{"query": "unterminated')
        call("nonexistent_tool", {"x": 1})
    else:
        content, reasoning = "BM25 has k1 and b.\n```json\n{\"answer\": \"k1 and b\"}\n```", None
    msg = {"role": "assistant", "content": content, "refusal": None}
    if reasoning:
        msg["reasoning"] = reasoning
        msg["reasoning_details"] = [{"type": "reasoning.text", "text": reasoning, "format": "unknown", "index": 0}]
    else:
        msg["reasoning"] = None
        msg["reasoning_details"] = [{"type": "reasoning.text", "text": "Final thoughts.", "format": "unknown",
                                     "index": 0}]
    if calls:
        msg["tool_calls"] = calls
    return {"id": f"gen-mock-{n}", "provider": "Mock", "model": body.get("model"), "object": "chat.completion",
            "created": int(time.time()), "choices": [{"logprobs": None, "finish_reason": "tool_calls" if calls else "stop",
                                                      "native_finish_reason": "stop", "index": 0, "message": msg}],
            "usage": {"prompt_tokens": 100 + n, "completion_tokens": 10, "total_tokens": 110 + n,
                      "completion_tokens_details": {"reasoning_tokens": 5}}}


def make(log: str):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            url_path = self.path
            if url_path.startswith("/r/"):
                url_path = "/" + url_path.split("/", 3)[3]
            path = url_path[3:] if url_path.startswith("/v1/") else url_path
            out = json.dumps(reply(json.loads(raw))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"seq": next(SEQ), "ts": time.time(), "method": "POST", "path": path,
                                    "url_path": url_path, "req_headers": dict(self.headers.items()),
                                    "req_text": raw.decode("utf-8"), "status": 200,
                                    "resp_headers": {"Content-Type": "application/json"},
                                    "resp_text": out.decode()}, ensure_ascii=False) + "\n")

        def log_message(self, *a):
            sys.stderr.write("mock: " + (a[0] % a[1:]) + "\n")
    return H


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default="0.0.0.0:8789")
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    host, port = a.listen.rsplit(":", 1)
    ThreadingHTTPServer((host, int(port)), make(a.log)).serve_forever()
