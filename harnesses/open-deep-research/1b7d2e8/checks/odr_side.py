#!/usr/bin/env python3
"""Open Deep Research's own graph, offline: every request it would send to the model is answered from a scenario.

Runs in ODR's Python (its frozen uv.lock; checks/odr-python.sh), never against an endpoint:

    odr_side.py --odr <checkout> --run-dir <runs/2026-12-10-open-deep-research-rec1> --scenario NAME --out DIR \
                --mcp-port PORT

- ODR starts through the run's own launcher (`odr_run.run`, the run's settings unless the scenario changes them),
  so the world log's `start` and `end` lines are made as in the run.
- Every socket connect fails except to 127.0.0.1 (the stand-in MCP search server the caller started with
  `bcp_mcp_server.py --stub-corpus`, which appends its exchanges to the same world log).
- The OpenAI SDK's requests to `http://mouseion.invalid/r/check/v1` never leave the process: httpx's transport
  records each one (method, path, headers, body bytes) and answers it from `scenarios.py`, in the recorder's format
  (`proxy/README.md`), `seq` in the order the requests were made.
- The SDK's and LangChain's retry waits are skipped (`asyncio.sleep` of retries returns at once).

Writes DIR/recording.jsonl (the recorder's lines), DIR/requests.jsonl (the bodies as sent), DIR/state.json (the
graph's final state, messages as dicts). Never prints keys (the key is a dummy).
"""
from __future__ import annotations

import argparse
import asyncio
import json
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
    p.add_argument("--odr", required=True)
    p.add_argument("--run-dir", required=True)
    p.add_argument("--scenario", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--mcp-port", type=int, required=True)
    p.add_argument("--world", required=True)
    a = p.parse_args()
    block_sockets()
    import os
    os.environ["OPENAI_BASE_URL"] = BASE
    os.environ["OPENAI_API_KEY"] = "sk-mouseion-check"
    for k in list(os.environ):
        if k.startswith(("LANGSMITH", "LANGCHAIN")):
            del os.environ[k]
    sys.path.insert(0, str(Path(a.odr) / "src"))
    sys.path.insert(0, str(Path(a.run_dir)))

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
        status, resp = sc.answer(json.loads(text) if text else None, seq)
        await asyncio.sleep(sc.delay(seq))  # lets parallel researchers interleave as a scenario wants
        rt = resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)
        lines.append({"seq": seq, "ts": time.time(), "method": request.method, "path": url_path.removeprefix("/v1"),
                      "url_path": url_path, "req_headers": {k: v for k, v in request.headers.items()
                                                            if k.lower() != "authorization"},
                      "req_text": text, "status": status, "resp_headers": {"content-type": "application/json"},
                      "resp_text": rt, "ttfb_s": 0.0, "latency_s": 0.0})
        return httpx.Response(status, headers={"content-type": "application/json"}, content=rt.encode("utf-8"),
                              request=request)

    httpx.AsyncHTTPTransport.handle_async_request = handle  # type: ignore[method-assign]

    # Retry waits: the OpenAI SDK's (`_sleep_for_retry` → anyio/asyncio sleep) and LangChain's RunnableRetry
    # (tenacity's AsyncRetrying sleep) return at once; everything else waits as written.
    import openai._base_client as obc
    real_sleep = asyncio.sleep

    async def no_sleep(*_: Any, **__: Any) -> None:
        await real_sleep(0)
    if hasattr(obc.AsyncAPIClient, "_sleep_for_retry"):
        async def sleep_for_retry(self: Any, *x: Any, **k: Any) -> None:
            await real_sleep(0)
        obc.AsyncAPIClient._sleep_for_retry = sleep_for_retry  # type: ignore[method-assign]
    import tenacity
    tenacity.asyncio._portable_async_sleep = no_sleep  # type: ignore[attr-defined]

    import odr_run
    cfg = {**odr_run.CONFIGURABLE, "mcp_config": {**odr_run.CONFIGURABLE["mcp_config"],
                                                  "url": f"http://127.0.0.1:{a.mcp_port}"}, **sc.configurable}
    state = asyncio.run(odr_run.run(sc.question, cfg, a.world))
    lines.sort(key=lambda x: x["seq"])
    (out / "recording.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), "utf-8")
    (out / "requests.jsonl").write_text("".join(x["req_text"] + "\n" for x in lines), "utf-8")

    def plain(v: Any) -> Any:
        if hasattr(v, "model_dump"):
            return v.model_dump()
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items()}
        if isinstance(v, list):
            return [plain(x) for x in v]
        return v
    (out / "state.json").write_text(json.dumps(plain(state), ensure_ascii=False, indent=1, default=str), "utf-8")
    print(f"{a.scenario}: {len(lines)} requests; final_report {len(str(state.get('final_report') or ''))} chars")
    return 0


if __name__ == "__main__":
    sys.exit(main())
