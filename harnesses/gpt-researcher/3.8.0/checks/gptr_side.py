#!/usr/bin/env python3
"""GPT-Researcher's own code, offline: every request it would send to the model is answered from a scenario.

Runs in GPT-Researcher's Python (gpt-researcher 0.17.0 at the run's pinned versions; checks/gptr-python.sh), never
against an endpoint:

    gptr_side.py --run-dir <runs/2026-12-10-gpt-researcher-rec1> --scenario NAME --out DIR --world FILE \
                 --retriever-port PORT

- GPT-Researcher starts through the run's own launcher (`gptr_run.run`, the run's settings), so the world log's
  `start` and `end` lines are made as in the run; `RETRIEVER_ENDPOINT` points at the stand-in BrowseComp-Plus
  retriever the caller started (`bcp_retriever_server.py --stub-corpus`, appending to the same world log).
- Every socket connect fails except to 127.0.0.1.
- The OpenAI SDK's requests to `http://mouseion.invalid/r/check/v1` never leave the process: httpx's transport
  records each one and answers it from `scenarios.py` in OpenRouter's shape (a JSON completion, or for `stream: true`
  OpenRouter's event stream: `reasoning` and `reasoning_details` deltas, content deltas, the finish chunk with usage,
  `[DONE]`), written in the recorder's format (`proxy/README.md`).
- GPT-Researcher's own retry waits (`asyncio.sleep` in `create_chat_completion`) and the SDK's return at once.

Writes DIR/recording.jsonl, DIR/requests.jsonl (the bodies as sent), DIR/result.json (report, error, context).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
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
        if host in ("127.0.0.1", "localhost", "::1"):
            return real_gai(host, *a, **k)
        raise socket.gaierror(f"Mouseion's check blocks name lookups: {host!r}")
    socket.getaddrinfo = gai  # type: ignore[assignment]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--run-dir", required=True)
    p.add_argument("--scenario", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--world", required=True)
    p.add_argument("--retriever-port", type=int, required=True)
    a = p.parse_args()
    block_sockets()
    os.environ["OPENAI_BASE_URL"] = BASE
    os.environ["OPENAI_API_KEY"] = "sk-mouseion-check"
    os.environ["RETRIEVER_ENDPOINT"] = f"http://127.0.0.1:{a.retriever_port}/search"
    for k in list(os.environ):
        if k.startswith(("LANGSMITH", "LANGCHAIN", "TAVILY", "TYPESAFE")):
            del os.environ[k]
    sys.path.insert(0, str(Path(a.run_dir)))

    try:  # openai 3.x sends through httpx2 (the run's pinned openai 3.66.0); 2.x through httpx
        import httpx2 as httpx
    except ImportError:
        import httpx
    import scenarios

    sc = scenarios.SCENARIOS[a.scenario]()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    lines: list[dict[str, Any]] = []
    counter = [0]
    real_handle = httpx.AsyncHTTPTransport.handle_async_request

    async def handle(self: Any, request: httpx.Request) -> httpx.Response:
        if request.url.host != HOST:
            return await real_handle(self, request)
        body = await request.aread()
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
        return httpx.Response(status, headers={"content-type": ctype}, content=resp.encode("utf-8"),
                              request=request)

    httpx.AsyncHTTPTransport.handle_async_request = handle  # type: ignore[method-assign]
    import openai._base_client as obc
    real_sleep = asyncio.sleep

    async def sleep_for_retry(self: Any, *x: Any, **k: Any) -> None:
        await real_sleep(0)
    if hasattr(obc.AsyncAPIClient, "_sleep_for_retry"):
        obc.AsyncAPIClient._sleep_for_retry = sleep_for_retry  # type: ignore[method-assign]
    import gpt_researcher.utils.llm as gllm

    class NoWait:
        @staticmethod
        async def sleep(*_: Any, **__: Any) -> None:
            await real_sleep(0)

        def __getattr__(self, n: str) -> Any:
            return getattr(asyncio, n)
    gllm.asyncio = NoWait()  # type: ignore[assignment]

    import gptr_run
    report, error = asyncio.run(gptr_run.run(sc.question, a.world))
    lines.sort(key=lambda x: x["seq"])
    (out / "recording.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), "utf-8")
    (out / "requests.jsonl").write_text("".join(x["req_text"] + "\n" for x in lines), "utf-8")
    (out / "result.json").write_text(json.dumps({"report": report, "error": error}, ensure_ascii=False, indent=1),
                                     "utf-8")
    print(f"{a.scenario}: {len(lines)} requests; report {len(report or '')} chars; error {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
