#!/usr/bin/env python3
"""DeerFlow's own code, offline: every request it would send to the model is answered from a scenario.

Runs in DeerFlow's Python (the v2.2.0 backend's locked environment, `uv sync --frozen --no-dev`; checks/README.md),
never against an endpoint:

    deerflow_side.py --run-dir <runs/2026-12-10-deerflow-rec1> --scenario NAME --out DIR --world FILE \
                     --question-file FILE --search-port PORT

- DeerFlow starts through the run's own launcher (`deerflow_run.py`: the run's config, its world log's `start` and
  `end` lines); `web_search` reaches the stand-in BrowseComp-Plus search the caller started
  (`bcp_searxng_server.py --stub-corpus --port PORT`, appending to the same world log): the config's
  `http://127.0.0.1:8088` is rewritten to that port in the request, nothing else.
- Every socket connect and name lookup fails except to 127.0.0.1 (so Jina's `web_fetch` and DuckDuckGo's
  `image_search` fail as they do in the sandbox, with the error texts of this process).
- The OpenAI SDK's requests to `http://mouseion.invalid/r/check/v1` never leave the process: httpx's transport
  records each one and answers it from `scenarios.py` in OpenRouter's shape, written in the recorder's format
  (`proxy/README.md`).

Writes DIR/recording.jsonl and DIR/result.txt (the launcher's exit and stderr tail).
"""
from __future__ import annotations

import argparse
import json
import os
import runpy
import socket
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

HOST = "mouseion.invalid"
BASE = f"http://{HOST}/r/check/v1"


def block_sockets() -> None:
    real = socket.socket.connect

    def connect(self: socket.socket, address: Any) -> Any:
        host = address[0] if isinstance(address, tuple) else address
        if host in ("127.0.0.1", "localhost", "::1"):
            return real(self, address)
        raise OSError(f"Mouseion's check blocks sockets: {address!r}")
    socket.socket.connect = connect  # type: ignore[method-assign]
    real_gai = socket.getaddrinfo

    def gai(host: Any, *a: Any, **k: Any) -> Any:
        if host in ("127.0.0.1", "localhost", "::1", HOST):
            return real_gai("127.0.0.1" if host == HOST else host, *a, **k)
        raise socket.gaierror(-2, "Name or service not known")
    socket.getaddrinfo = gai  # type: ignore[assignment]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--run-dir", required=True)
    p.add_argument("--scenario", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--question-file", required=True)
    p.add_argument("--search-port", type=int, required=True)
    a = p.parse_args()
    block_sockets()
    os.environ["OPENAI_BASE_URL"] = BASE
    os.environ["OPENAI_API_KEY"] = "mouseion-sandbox-no-key"
    for k in list(os.environ):
        if k.startswith(("LANGSMITH", "LANGCHAIN", "LANGFUSE", "TAVILY", "JINA", "SERPER", "BRAVE")):
            del os.environ[k]
    import httpx
    import scenarios

    sc = scenarios.SCENARIOS[a.scenario]()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    lines: list[dict[str, Any]] = []
    counter = [0]
    real_handle = httpx.HTTPTransport.handle_request
    real_ahandle = httpx.AsyncHTTPTransport.handle_async_request

    def answer(request: Any, body: bytes) -> Any:
        counter[0] += 1
        seq = counter[0]
        text = body.decode("utf-8")
        path = request.url.raw_path.decode()
        url_path = path.split("/r/check", 1)[1]
        req = json.loads(text) if text else None
        status, resp, ctype = sc.answer(req, seq)
        lines.append({"seq": seq, "ts": time.time(), "method": request.method, "path": url_path.removeprefix("/v1"),
                      "url_path": url_path, "req_headers": {k: v for k, v in request.headers.items()
                                                            if k.lower() != "authorization"},
                      "req_text": text, "status": status, "resp_headers": {"content-type": ctype},
                      "resp_text": resp, "ttfb_s": 0.0, "latency_s": 0.0})
        return httpx.Response(status, headers={"content-type": ctype}, content=resp.encode("utf-8"), request=request)

    def search_port(request: Any) -> None:
        if request.url.host == "127.0.0.1" and request.url.port == 8088:
            request.url = request.url.copy_with(port=a.search_port)

    def handle(self: Any, request: Any) -> Any:
        if request.url.host != HOST:
            search_port(request)
            return real_handle(self, request)
        return answer(request, request.read())

    async def ahandle(self: Any, request: Any) -> Any:
        if request.url.host != HOST:
            search_port(request)
            return await real_ahandle(self, request)
        return answer(request, await request.aread())

    httpx.HTTPTransport.handle_request = handle  # type: ignore[method-assign]
    httpx.AsyncHTTPTransport.handle_async_request = ahandle  # type: ignore[method-assign]
    import openai._base_client as obc
    obc.SyncAPIClient._sleep_for_retry = lambda self, *x, **k: None  # type: ignore[method-assign]

    def exit_hook(code: int = 0) -> None:
        raise SystemExit(code)
    os._exit = exit_hook  # type: ignore[assignment]  the launcher's quick exit, caught here
    sys.argv = ["deerflow_run.py", "--question-file", a.question_file, "--world", a.world,
                "--answer", str(out / "answer.md"), "--config-out", str(out / "config.yaml")]
    code: Any = 0
    try:
        runpy.run_path(str(Path(a.run_dir) / "deerflow_run.py"), run_name="__main__")
    except SystemExit as e:
        code = e.code
    lines.sort(key=lambda x: x["seq"])
    (out / "recording.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), "utf-8")
    (out / "result.txt").write_text(f"exit {code}\n", "utf-8")
    print(f"{a.scenario}: {len(lines)} requests; exit {code}")
    return 0


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    import posix
    posix._exit(rc)   # DeerFlow's background threads (the memory queue's timer) are not waited for, as in the run
