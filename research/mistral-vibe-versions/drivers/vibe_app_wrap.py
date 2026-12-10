"""Mistral Vibe's app-server, offline: blocks non-Unix sockets, swaps httpx/httpx2 transports for a recorder that
answers from a scenario (SSE when the request streams), then runs vibe.app_server.stdio:main as the wheel's
`vibe-app-server` script does. Launched by vibe-rs through VIBE_APP_SERVER_CMD:
  VIBE_APP_SERVER_CMD="<venv>/bin/python -I vibe_app_wrap.py" VIBE_SCENARIO=<scenario.json> VIBE_OUT=<dir>
"""
import json
import os
import socket
import sys
import time
from pathlib import Path

SCENARIO = json.loads(Path(os.environ["VIBE_SCENARIO"]).read_text("utf-8"))
OUT = Path(os.environ["VIBE_OUT"])
OUT.mkdir(parents=True, exist_ok=True)
_orig_connect = socket.socket.connect


def _connect(self, addr):
    if self.family == socket.AF_UNIX:
        return _orig_connect(self, addr)
    with (OUT / "blocked.txt").open("a") as f:
        f.write(repr(addr) + "\n")
    raise OSError(f"network blocked: {addr!r}")


socket.socket.connect = _connect

answers = list(SCENARIO["answers"])
state = {"n": 0}
ENDPOINT_HOST = SCENARIO["base_url"].split("/")[2].split(":")[0]


def _sse(reply, model="kit.glm-5.3-flash", rid="chatcmpl-x", prompt_tokens=1274):
    """vLLM-style chunks for one reply: role, reasoning pieces, content pieces, tool-call pieces, finish, usage."""
    def chunk(delta, finish=None, usage=None):
        c = {"id": rid, "object": "chat.completion.chunk", "created": 1795634855, "model": model,
             "choices": [{"index": 0, "delta": delta, "logprobs": None, "finish_reason": finish}]}
        if usage is not None:
            c["choices"] = []
            c["usage"] = usage
        return "data: " + json.dumps(c, ensure_ascii=False, separators=(",", ":")) + "\n\n"
    out = [chunk({"role": "assistant", "content": ""})]
    for piece in reply.get("reasoning_pieces", []):
        out.append(chunk({reply.get("reasoning_key", "reasoning_content"): piece}))
    for piece in reply.get("content_pieces", []):
        out.append(chunk({"content": piece}))
    for i, tc in enumerate(reply.get("tool_calls", [])):
        args = tc["arguments"]
        half = len(args) // 2
        out.append(chunk({"tool_calls": [{"index": i, "id": tc["id"], "type": "function",
                                          "function": {"name": tc["name"], "arguments": args[:half]}}]}))
        out.append(chunk({"tool_calls": [{"index": i, "function": {"arguments": args[half:]}}]}))
    out.append(chunk({}, finish=reply.get("finish", "tool_calls" if reply.get("tool_calls") else "stop")))
    out.append(chunk({}, usage=reply.get("usage", {"prompt_tokens": prompt_tokens, "total_tokens": prompt_tokens + 87, "completion_tokens": 87,
                                "prompt_tokens_details": {"cached_tokens": 954}})))
    out.append("data: [DONE]\n\n")
    return "".join(out)


def _record_and_answer(method, url, headers, body):
    state["n"] += 1
    n = state["n"]
    (OUT / f"req{n}.bin").write_bytes(body)
    with (OUT / "requests.jsonl").open("a") as f:
        f.write(json.dumps({"n": n, "t": time.time(), "method": method, "url": url, "headers": headers,
                            "body": body.decode("utf-8", "replace")}, ensure_ascii=False) + "\n")
    host = url.split("/")[2].split(":")[0]
    if host != ENDPOINT_HOST:
        return 503, {"content-type": "text/plain"}, b"offline"
    if method != "POST":
        a = SCENARIO.get("get_answers", {}).get(url.split("?")[0].rsplit("/", 1)[-1])
        if a is None:
            return 404, {"content-type": "application/json"}, b'{"error":"not found"}'
        return 200, {"content-type": "application/json"}, json.dumps(a).encode()
    a = answers.pop(0) if answers else {"status": 500, "json": {"error": {"message": "scenario exhausted"}}}
    if "status" in a and a["status"] != 200:
        return a["status"], {"content-type": "application/json"}, json.dumps(a.get("json", {})).encode()
    try:
        req = json.loads(body)
    except ValueError:
        req = {}
    if req.get("stream"):
        return 200, {"content-type": "text/event-stream"}, _sse(a, prompt_tokens=len(body) // 4).encode()
    msg = {"role": "assistant", "content": "".join(a.get("content_pieces", [])) or None}
    if a.get("reasoning_pieces"):
        msg["reasoning_content"] = "".join(a["reasoning_pieces"])
    if a.get("tool_calls"):
        msg["tool_calls"] = [{"id": t["id"], "type": "function",
                              "function": {"name": t["name"], "arguments": t["arguments"]}} for t in a["tool_calls"]]
    resp = {"id": "chatcmpl-x", "object": "chat.completion", "created": 1795634855, "model": "kit.glm-5.3-flash",
            "choices": [{"index": 0, "message": msg, "finish_reason": a.get("finish", "stop")}],
            "usage": {"prompt_tokens": 1274, "total_tokens": 1361, "completion_tokens": 87}}
    return 200, {"content-type": "application/json"}, json.dumps(resp).encode()


for modname in ("httpx", "httpx2"):
    try:
        mod = __import__(modname)
    except ImportError:
        continue

    def _mk(mod):
        def handle(self, request):
            body = request.read()
            st, hdrs, content = _record_and_answer(request.method, str(request.url), dict(request.headers), body)
            return mod.Response(st, headers=hdrs, content=content, request=request)

        async def ahandle(self, request):
            body = await request.aread()
            st, hdrs, content = _record_and_answer(request.method, str(request.url), dict(request.headers), body)
            return mod.Response(st, headers=hdrs, content=content, request=request)
        return handle, ahandle

    h, ah = _mk(mod)
    mod.HTTPTransport.handle_request = h
    mod.AsyncHTTPTransport.handle_async_request = ah

sys.argv[0] = "vibe-app-server"
from vibe.app_server.stdio import main  # noqa: E402

main()
