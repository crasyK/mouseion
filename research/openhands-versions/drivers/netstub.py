"""Offline network stub for driving a harness's own code.

- Every DNS lookup and every socket connect from Python is logged and refused.
- httpx's sync and async transports are replaced: a request to the model host is
  recorded (method, URL, headers, raw body) and answered by a scripted responder;
  any other httpx request is logged and refused.
Run under `strace -f -e trace=connect -e inject=connect:error=ENETUNREACH` as a second
line of defence (native code).
"""
import json
import os
import socket
import threading
import time

_lock = threading.Lock()
STATE = {"n": 0, "outdir": None, "model_host": None, "responder": None}


def _log(name, rec):
    with _lock:
        with open(os.path.join(STATE["outdir"], name), "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _blocked_getaddrinfo(host, *a, **k):
    _log("blocked.jsonl", {"t": time.time(), "kind": "getaddrinfo", "host": str(host)})
    raise socket.gaierror(socket.EAI_NONAME, "blocked by netstub")


_orig_connect = socket.socket.connect


def _blocked_connect(self, addr):
    _log("blocked.jsonl", {"t": time.time(), "kind": "connect", "addr": repr(addr)})
    raise OSError(101, "blocked by netstub")


def install(outdir, model_host, responder):
    import httpx

    STATE.update(outdir=outdir, model_host=model_host, responder=responder)
    os.makedirs(outdir, exist_ok=True)
    socket.getaddrinfo = _blocked_getaddrinfo
    socket.socket.connect = _blocked_connect
    socket.socket.connect_ex = lambda self, addr: (_blocked_connect(self, addr), 1)[1]

    def handle(request):
        url = str(request.url)
        body = request.read()
        if request.url.host != model_host:
            _log("blocked.jsonl", {"t": time.time(), "kind": "httpx", "method": request.method, "url": url})
            raise httpx.ConnectError("blocked by netstub", request=request)
        with _lock:
            STATE["n"] += 1
            n = STATE["n"]
        headers = [[k, ("<redacted>" if k.lower() in ("authorization", "api-key", "x-api-key") else v)]
                   for k, v in request.headers.items()]
        with open(os.path.join(outdir, f"req-{n:03d}.body"), "wb") as f:
            f.write(body)
        meta = {"n": n, "t": time.time(), "thread": threading.current_thread().name,
                "method": request.method, "url": url, "headers": headers, "body_bytes": len(body)}
        status, rheaders, rbody, rtype = responder(n, request, body)
        meta["answered"] = {"status": status, "type": rtype}
        with open(os.path.join(outdir, f"req-{n:03d}.json"), "w") as f:
            json.dump(meta, f, indent=1, ensure_ascii=False)
        return httpx.Response(status, headers=rheaders, stream=httpx.ByteStream(rbody), request=request)

    def sync_handle(self, request):
        return handle(request)

    async def async_handle(self, request):
        r = handle(request)
        data = r.stream._stream if hasattr(r.stream, "_stream") else b""
        return httpx.Response(r.status_code, headers=r.headers, content=data, request=request)

    httpx.HTTPTransport.handle_request = sync_handle
    httpx.AsyncHTTPTransport.handle_async_request = async_handle


def sse(chunks):
    out = b""
    for c in chunks:
        out += b"data: " + json.dumps(c, ensure_ascii=False).encode() + b"\n\n"
    out += b"data: [DONE]\n\n"
    return out


def stream_reply(model, reply, idn):
    """KIT-like streamed answer: reasoning_content deltas, then content deltas, then finish."""
    base = {"id": f"chatcmpl-{idn}", "object": "chat.completion.chunk", "created": 1764115200, "model": model}
    chunks = []
    first = True
    for piece in _split(reply.get("reasoning", "")):
        d = {"reasoning_content": piece}
        if first:
            d = {"role": "assistant", "content": None, "reasoning_content": piece}
            first = False
        chunks.append({**base, "choices": [{"index": 0, "delta": d, "finish_reason": None}]})
    for piece in _split(reply.get("content", "")):
        d = {"content": piece}
        if first:
            d = {"role": "assistant", "content": piece}
            first = False
        chunks.append({**base, "choices": [{"index": 0, "delta": d, "finish_reason": None}]})
    for tc in reply.get("tool_call_chunks", []):
        chunks.append({**base, "choices": [{"index": 0, "delta": tc, "finish_reason": None}]})
    chunks.append({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": reply.get("finish_reason", "stop")}],
                   "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}})
    return sse(chunks)


def json_reply(model, reply, idn):
    msg = {"role": "assistant", "content": reply.get("content")}
    if reply.get("reasoning") is not None:
        msg["reasoning_content"] = reply["reasoning"]
    if reply.get("tool_calls"):
        msg["tool_calls"] = reply["tool_calls"]
    if "provider_specific_fields" in reply:
        msg["provider_specific_fields"] = reply["provider_specific_fields"]
    return json.dumps({"id": f"chatcmpl-{idn}", "object": "chat.completion", "created": 1764115200, "model": model,
                       "choices": [{"index": 0, "message": msg, "finish_reason": reply.get("finish_reason", "stop")}],
                       "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}},
                      ensure_ascii=False).encode()


def _split(text, n=3):
    if not text:
        return []
    size = max(1, len(text) // n)
    return [text[i:i + size] for i in range(0, len(text), size)]
