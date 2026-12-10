#!/usr/bin/env python3
"""BrowseComp-Plus's own MCP search server (`searcher/mcp_server.py`, unchanged) with a logging layer: the world
of the Open Deep Research recordings and the place where its raw answers are cut (decision 32).

    python bcp_mcp_server.py --bcp <BrowseComp-Plus checkout> --log <mouseion-world.jsonl> [--stub-corpus FILE] \
        -- <mcp_server.py's own arguments>

The run (Dockerfile) starts it as
    --searcher-type bm25 --index-path /index/bm25 --transport streamable-http --port 8000
(BrowseComp-Plus's documented BM25 command plus the streamable-HTTP transport ODR's MCP client needs; k 5 and
snippets of 512 Qwen3-0.6B tokens are mcp_server.py's defaults; no `get_document`, which is off by default).

What it changes, and only here: `FastMCP.run` is replaced by the same `run_http_async` call with one extra ASGI
middleware, the tap, which appends every HTTP exchange of the MCP endpoint to `--log` as one JSON line:
`{kind: "mcp", seq, ts, ts_end, method, path, req_headers, req_text, status, resp_headers, resp_text}`, the bodies
exactly as sent and received (the server's event stream whole). ODR's MCP client (langchain-mcp-adapters, mcp)
is harness code, so the copy rebuilds from these bytes what the model sees.

`--stub-corpus` (Mouseion's static check only): a JSON list of `{docid, contents, score?}` served by a stand-in
`pyserini.search.lucene.LuceneSearcher`, so BrowseComp-Plus's own `BM25Searcher`, tools and FastMCP run without
Java, Pyserini or the index; hits are the documents whose contents contain a query word, in file order. The
tokenizer is read from `$MOUSEION_QWEN3_TOKENIZER` (a directory) when set, else from the Hugging Face cache.
"""
from __future__ import annotations

import argparse
import importlib.machinery
import json
import os
import sys
import time
import types
from pathlib import Path
from typing import Any

KEPT_HEADERS = ("content-type", "accept", "mcp-session-id", "mcp-protocol-version", "last-event-id")


class Tap:
    """Pure ASGI middleware: one log line per HTTP exchange (request and response bodies whole)."""

    seq = 0

    def __init__(self, app: Any, log: str) -> None:
        self.app, self.log = app, log

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        Tap.seq += 1
        e: dict[str, Any] = {"kind": "mcp", "seq": Tap.seq, "ts": time.time(), "method": scope["method"],
                             "path": scope["path"],
                             "req_headers": {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]
                                             if k.decode("latin-1").lower() in KEPT_HEADERS}}
        req, resp = bytearray(), bytearray()

        async def rcv() -> dict:
            m = await receive()
            if m["type"] == "http.request":
                req.extend(m.get("body", b""))
            return m

        async def snd(m: dict) -> None:
            if m["type"] == "http.response.start":
                e["status"] = m["status"]
                e["resp_headers"] = {k.decode("latin-1"): v.decode("latin-1") for k, v in m.get("headers", [])}
            elif m["type"] == "http.response.body":
                resp.extend(m.get("body", b""))
            await send(m)

        try:
            await self.app(scope, rcv, snd)
        finally:
            e["ts_end"] = time.time()
            e["req_text"] = req.decode("utf-8", "replace")
            e["resp_text"] = resp.decode("utf-8", "replace")
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")


def stub_modules(corpus_file: str) -> list[str]:
    """Stand-ins for the imports BrowseComp-Plus's searchers make at import time (faiss, torch, tevatron, pyserini),
    with a LuceneSearcher over a small JSON corpus. Static check only."""
    docs = json.loads(Path(corpus_file).read_text("utf-8"))

    class Hit:
        def __init__(self, d: dict) -> None:
            self.docid, self.score = d["docid"], float(d.get("score", 1.0))
            raw = json.dumps({"id": d["docid"], "contents": d["contents"]})
            self.lucene_document = types.SimpleNamespace(get=lambda k: raw)

    class Doc:
        def __init__(self, d: dict) -> None:
            self._raw = json.dumps({"id": d["docid"], "contents": d["contents"]})

        def raw(self) -> str:
            return self._raw

    class LuceneSearcher:
        def __init__(self, path: str) -> None:
            self.docs = docs

        def search(self, q: str, k: int = 10) -> list:
            words = [w for w in q.lower().split() if w]
            return [Hit(d) for d in self.docs if any(w in d["contents"].lower() for w in words)][:k]

        def doc(self, docid: str) -> Any:
            return next((Doc(d) for d in self.docs if d["docid"] == docid), None)

    made: list[str] = []

    def module(name: str, **attrs: Any) -> types.ModuleType:
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        m.__spec__ = importlib.machinery.ModuleSpec(name, None)  # find_spec works; no distribution, so "absent"
        sys.modules[name] = m
        made.append(name)
        return m

    for name in ("faiss", "torch", "datasets", "tevatron", "tevatron.retriever", "tevatron.retriever.driver",
                 "tevatron.retriever.driver.encode", "tevatron.retriever.searcher", "tevatron.retriever.arguments",
                 "tqdm", "numpy"):
        if name in sys.modules:
            continue
        try:
            __import__(name)
        except Exception:  # noqa: BLE001
            module(name, load_dataset=None, ModelArguments=object, DenseModel=object, FaissFlatSearcher=object,
                   tqdm=lambda x, **k: x)
    module("pyserini")
    module("pyserini.search")
    module("pyserini.search.lucene", LuceneSearcher=LuceneSearcher)
    return made


def main() -> None:
    argv = sys.argv[1:]
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    own = argv[: argv.index("--")] if "--" in argv else argv
    p = argparse.ArgumentParser()
    p.add_argument("--bcp", required=True, help="the BrowseComp-Plus checkout (its searcher/ directory is used)")
    p.add_argument("--log", required=True)
    p.add_argument("--stub-corpus")
    a = p.parse_args(own)

    searcher_dir = Path(a.bcp) / "searcher"
    sys.path.insert(0, str(searcher_dir))
    stubs = stub_modules(a.stub_corpus) if a.stub_corpus else []
    tok_dir = os.environ.get("MOUSEION_QWEN3_TOKENIZER")
    if tok_dir:
        import transformers
        original = transformers.AutoTokenizer.from_pretrained
        transformers.AutoTokenizer.from_pretrained = classmethod(  # type: ignore[assignment]
            lambda cls, name, *x, **k: original(tok_dir if name == "Qwen/Qwen3-0.6B" else name, *x, **k))

    import anyio
    from fastmcp import FastMCP
    from starlette.middleware import Middleware

    def run(self: Any, transport: str = "stdio", **kw: Any) -> None:
        if transport == "stdio":
            raise SystemExit("the tap needs an HTTP transport (--transport streamable-http)")
        mw = [Middleware(Tap, log=a.log)]
        anyio.run(lambda: self.run_http_async(transport=transport, middleware=mw, **kw))

    FastMCP.run = run  # type: ignore[method-assign]
    import mcp_server  # BrowseComp-Plus's own module, unchanged
    for name in stubs:  # the searchers hold their references; transformers must not find the stand-ins later
        if not name.startswith("pyserini"):
            sys.modules.pop(name, None)
    sys.argv = [str(searcher_dir / "mcp_server.py"), *rest]
    mcp_server.main()


if __name__ == "__main__":
    main()
