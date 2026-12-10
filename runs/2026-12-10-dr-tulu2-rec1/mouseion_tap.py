"""The world's tap: DR Tulu 2's own search and terminal service (drtulu2.services.bm25_server:create_app, as the
image's CMD serves it) with one ASGI middleware that writes every HTTP exchange to the world log. Nothing in the
service changes.

    python -m uvicorn mouseion_tap:create_app --factory --host 0.0.0.0 --port 8000     (PYTHONPATH=/opt/mouseion)

One JSON line per exchange to $MOUSEION_SVC_LOG: {"kind": "http", "n", "method", "path", "query", "req" (body text, or "req_b64"),
"status", "headers" (response, as sent), "resp" (body text, or "resp_b64")}. GET /health (Docker's health check) is not logged.
This is the cut of decision 32: the service's answers are the world; everything the client does with them (the
search results' text, the URL fetch, the page cache, the terminal's JSON rendering, the errors) is harness code.
"""
from __future__ import annotations

import base64
import itertools
import json
import os
import time

from drtulu2.services.bm25_server import create_app as _create_app

LOG = os.environ.get("MOUSEION_SVC_LOG", "/out/world-svc.jsonl")
_n = itertools.count()


def _body(name: str, data: bytearray) -> dict:
    """The body as text, or as base64 under <name>_b64 when it isn't UTF-8."""
    try:
        return {name: bytes(data).decode("utf-8")}
    except UnicodeDecodeError:
        return {name + "_b64": base64.b64encode(bytes(data)).decode()}


class Tap:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (scope["method"] == "GET" and scope["path"] == "/health"):
            return await self.app(scope, receive, send)
        req = bytearray()
        status, headers, resp = None, [], bytearray()

        async def recv():
            msg = await receive()
            if msg["type"] == "http.request":
                req.extend(msg.get("body", b""))
            return msg

        async def snd(msg):
            nonlocal status, headers
            if msg["type"] == "http.response.start":
                status = msg["status"]
                headers = [[k.decode("latin-1"), v.decode("latin-1")] for k, v in msg.get("headers", [])]
            elif msg["type"] == "http.response.body":
                resp.extend(msg.get("body", b""))
            await send(msg)

        error = None
        try:
            await self.app(scope, recv, snd)
        except BaseException as e:  # noqa: BLE001
            error = f"{type(e).__name__}: {e}"
            raise
        finally:
            entry = {"ts": time.time(), "kind": "http", "n": next(_n), "method": scope["method"],
                     "path": scope["path"], "query": scope.get("query_string", b"").decode("latin-1"),
                     **_body("req", req), "status": status, "headers": headers, **_body("resp", resp)}
            if error:
                entry["error"] = error
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def create_app():
    return Tap(_create_app())
