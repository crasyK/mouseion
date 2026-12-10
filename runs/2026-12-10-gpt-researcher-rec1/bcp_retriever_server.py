#!/usr/bin/env python3
"""BrowseComp-Plus's own search (`searcher/searchers/bm25_searcher.py` and the `search` tool of `searcher/tools.py`,
both unchanged) behind GPT-Researcher's documented custom-retriever contract: the world of the GPT-Researcher
recordings and the place where its raw answers are cut (decision 32).

    python bcp_retriever_server.py --bcp <BrowseComp-Plus checkout> --log <mouseion-world.jsonl> \
        [--stub-corpus FILE] [--port 8000] [--k 5] [--snippet-max-tokens 512] -- <BM25Searcher's own arguments>

The run (Dockerfile, container-run.sh) starts it as `... -- --index-path /index/bm25`.

GPT-Researcher's `custom` retriever (`gpt_researcher/retrievers/custom/custom.py`) sends
`GET $RETRIEVER_ENDPOINT?query=<q>` (plus any `RETRIEVER_ARG_*`, none here) and expects a JSON list of
`{url, raw_content}`. This server answers `GET /search` with BrowseComp-Plus's `search` tool's hits exactly as its MCP
server computes them for Open Deep Research's recordings (BM25 over the prebuilt Lucene index, k 5, the snippet cut
to 512 Qwen3-0.6B tokens: the same world, the same answers for the same query), each mapped to
`{"url": "https://browsecomp-plus.invalid/doc/<docid>", "raw_content": <snippet>}`. BrowseComp-Plus's index stores
no URLs; the `.invalid` host says the address is ours. The body is `json.dumps(..., ensure_ascii=False)` in UTF-8.
Searches run one at a time (a plain, single-threaded HTTPServer: Pyserini's JVM is never entered from two threads).

The log: one JSON line per HTTP exchange, `{kind: "search", seq, ts, ts_end, method, path, status, resp_headers,
resp_text}` (`path` raw, with its query string as GPT-Researcher's `requests` encoded it; `resp_text` the body
exactly as sent). GPT-Researcher's parsing of that body (`requests`' `.json()`, the retriever's clean-up) and
everything after it is harness code, rebuilt by the copy from these bytes.

`--stub-corpus` (Mouseion's static check only): a JSON list of `{docid, contents, score?}` served by a stand-in
`pyserini.search.lucene.LuceneSearcher` (hits: the documents whose contents contain a query word, in file order), so
BrowseComp-Plus's own `BM25Searcher` and `search` tool run without Java, Pyserini or the index. The tokenizer is read
from `$MOUSEION_QWEN3_TOKENIZER` (a directory) when set, else from the Hugging Face cache.
"""
from __future__ import annotations

import argparse
import importlib.machinery
import json
import os
import sys
import time
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

URL = "https://browsecomp-plus.invalid/doc/{docid}"


def stub_modules(corpus_file: str) -> list[str]:
    """A LuceneSearcher over a small JSON corpus (static check only)."""
    docs = json.loads(Path(corpus_file).read_text("utf-8"))

    class Hit:
        def __init__(self, d: dict) -> None:
            self.docid, self.score = d["docid"], float(d.get("score", 1.0))
            raw = json.dumps({"id": d["docid"], "contents": d["contents"]})
            self.lucene_document = types.SimpleNamespace(get=lambda k: raw)

    class LuceneSearcher:
        def __init__(self, path: str) -> None:
            self.docs = docs

        def search(self, q: str, k: int = 10) -> list:
            words = [w for w in q.lower().split() if w]
            return [Hit(d) for d in self.docs if any(w in d["contents"].lower() for w in words)][:k]

        def doc(self, docid: str) -> Any:
            return None

    made: list[str] = []

    def module(name: str, **attrs: Any) -> None:
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        m.__spec__ = importlib.machinery.ModuleSpec(name, None)  # find_spec works; no distribution, so "absent"
        sys.modules[name] = m
        made.append(name)

    # searchers/__init__.py imports the dense searchers too (faiss, torch, tevatron): stand-ins when absent, as
    # Open Deep Research's bcp_mcp_server.py does.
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


class FakeMCP:
    """Takes the functions `register_tools` decorates, so BrowseComp-Plus's own `search` tool runs unchanged."""

    def __init__(self) -> None:
        self.tools: dict[str, Any] = {}

    def tool(self, name: str, description: str = "") -> Any:
        def deco(f: Any) -> Any:
            self.tools[name] = f
            return f
        return deco


def main() -> None:
    argv = sys.argv[1:]
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    own = argv[: argv.index("--")] if "--" in argv else argv
    p = argparse.ArgumentParser()
    p.add_argument("--bcp", required=True, help="the BrowseComp-Plus checkout (its searcher/ directory is used)")
    p.add_argument("--log", required=True)
    p.add_argument("--stub-corpus")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--k", type=int, default=5)                    # mcp_server.py's default
    p.add_argument("--snippet-max-tokens", type=int, default=512)  # mcp_server.py's default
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

    from searchers.bm25_searcher import BM25Searcher  # BrowseComp-Plus's own
    from tools import register_tools                  # BrowseComp-Plus's own
    for name in stubs:  # the searchers hold their references; transformers must not find the stand-ins later
        if not name.startswith("pyserini"):
            sys.modules.pop(name, None)

    sp = argparse.ArgumentParser()
    BM25Searcher.parse_args(sp)
    searcher = BM25Searcher(sp.parse_args(rest))
    mcp = FakeMCP()
    register_tools(mcp, searcher, a.snippet_max_tokens, a.k, False)  # type: ignore[arg-type]
    search = mcp.tools["search"]
    log = a.log
    seq = [0]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *x: Any) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            seq[0] += 1
            e: dict[str, Any] = {"kind": "search", "seq": seq[0], "ts": time.time(), "method": "GET",
                                 "path": self.path}
            u = urlsplit(self.path)
            q = parse_qs(u.query, keep_blank_values=True).get("query")
            if u.path != "/search" or not q:
                status, body = 404, json.dumps({"error": "GET /search?query=... only"})
            else:
                try:
                    hits = search(q[0])
                    status = 200
                    body = json.dumps([{"url": URL.format(docid=h["docid"]), "raw_content": h["snippet"]}
                                       for h in hits], ensure_ascii=False)
                except Exception as ex:  # noqa: BLE001
                    status, body = 500, json.dumps({"error": f"{type(ex).__name__}: {ex}"})
            data = body.encode("utf-8")
            headers = {"Content-Type": "application/json; charset=utf-8", "Content-Length": str(len(data))}
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)
            e.update(status=status, resp_headers=headers, resp_text=body, ts_end=time.time())
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")

    srv = HTTPServer(("127.0.0.1", a.port), Handler)
    print(f"BrowseComp-Plus retriever on http://127.0.0.1:{a.port}/search (k={a.k}, "
          f"snippet_max_tokens={a.snippet_max_tokens}{', stub corpus' if a.stub_corpus else ''})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
