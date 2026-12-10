#!/usr/bin/env python3
"""BrowseComp-Plus's own search (`searcher/searchers/bm25_searcher.py` and the `search` tool of `searcher/tools.py`,
both unchanged) behind SearXNG's JSON search API, the contract of DeerFlow's SearXNG `web_search` provider
(`deerflow/community/searxng/`): the world of the DeerFlow recordings and the place where its raw answers are cut
(decision 32). GPT-Researcher's `bcp_retriever_server.py` (runs/2026-12-10-gpt-researcher-rec1/) with only the HTTP
contract changed.

    python bcp_searxng_server.py --bcp <BrowseComp-Plus checkout> --log <mouseion-world.jsonl> \
        [--stub-corpus FILE] [--port 8088] [--k 5] [--snippet-max-tokens 512] -- <BM25Searcher's own arguments>

DeerFlow's `SearxngClient.search` sends `GET <base_url>/search?q=<q>&format=json&language=auto&pageno=<n>` (plus
`time_range` when the model gives one) and reads `results`, a list of `{title, url, content}`; it walks `pageno` until
it has `max_results` (5) rows, a page adds nothing new, or 5 pages. This server answers page 1 with BrowseComp-Plus's
`search` hits exactly as its MCP server computes them for Open Deep Research's recordings (BM25 over the prebuilt
Lucene index, k 5, the snippet cut to 512 Qwen3-0.6B tokens: the same world, the same hits for the same query) and
every later page with no results (BrowseComp-Plus's search has one page of k hits). Each hit becomes

    {"title": <title>, "url": "https://browsecomp-plus.invalid/doc/<docid>", "content": <snippet>}

BrowseComp-Plus's index stores no titles or URLs: the `.invalid` host says the address is ours, and the title is the
snippet's own (its first non-empty line, with a leading `title:` and Markdown `#`s removed, cut to 120 characters;
`Document <docid>` when the snippet is empty). `time_range` is accepted and ignored (the corpus has no dates). The
body is `{"query": <q>, "number_of_results": <n>, "results": [...]}`, `json.dumps(..., ensure_ascii=False)` in
UTF-8. Searches run one at a time (a plain, single-threaded HTTPServer: Pyserini's JVM is never entered from two
threads).

The log: one JSON line per HTTP exchange, `{kind: "search", seq, ts, ts_end, method, path, status, resp_headers,
resp_text}` (`path` raw, with its query string as httpx encoded it; `resp_text` the body exactly as sent).
DeerFlow's parsing of that body and everything after it (the provider's row checks, `safe_public_result_url`, the
tool's JSON) is harness code, rebuilt by the copy from these bytes.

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


def title(docid: str, snippet: str) -> str:
    """The snippet's first non-empty line, without a leading `title:` or Markdown `#`s, at most 120 characters."""
    for line in (snippet or "").splitlines():
        t = line.strip().lstrip("#").strip()
        if t.lower().startswith("title:"):
            t = t[6:].strip()
        if t and t != "---":
            return t[:120]
    return f"Document {docid}"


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
    p.add_argument("--port", type=int, default=8088)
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
            qs = parse_qs(u.query, keep_blank_values=True)
            q = qs.get("q")
            if u.path != "/search" or not q:
                status, body = 404, json.dumps({"error": "GET /search?q=...&format=json only"})
            else:
                try:
                    page = int((qs.get("pageno") or ["1"])[0])
                    hits = search(q[0]) if page == 1 else []
                    rows = [{"title": title(h["docid"], h["snippet"]), "url": URL.format(docid=h["docid"]),
                             "content": h["snippet"]} for h in hits]
                    status = 200
                    body = json.dumps({"query": q[0], "number_of_results": len(rows), "results": rows},
                                      ensure_ascii=False)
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
    print(f"BrowseComp-Plus SearXNG stand-in on http://127.0.0.1:{a.port}/search (k={a.k}, "
          f"snippet_max_tokens={a.snippet_max_tokens}{', stub corpus' if a.stub_corpus else ''})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
