# The world: local, free search over MCP

ODR searches through Tavily, OpenAI's or Anthropic's native search, or **MCP tools** (`mcp_config`). Only MCP is
local and free, and it needs no code change: `search_api: "none"` plus `mcp_config: {url, tools, auth_required}`.
ODR's `load_mcp_tools` connects with `MultiServerMCPClient({"server_1": {"url": url.rstrip("/") + "/mcp",
"transport": "streamable_http"}})`, keeps the tools named in `tools`, and offers them to the researchers only.

## The choice: BrowseComp-Plus's own MCP server (recommended, the conservative option)

| | BrowseComp-Plus `searcher/mcp_server.py` | DR Tulu 2's BM25 corpus server | a small MCP server of ours |
|---|---|---|---|
| Source | `texttron/BrowseComp-Plus` 046949032b03, MIT | `allenai/dr-tulu2` 9ef5fd0db83c, Apache-2.0 | — |
| Protocol | **MCP** (FastMCP 2.9.2), `search` (and `get_document` with `--get-document`) | FastAPI HTTP (`/search`, `/get_content`): **not MCP** | MCP |
| ODR unchanged? | yes: `--transport streamable-http`, path `/mcp` | no: needs a shim (an MCP server wrapping it), i.e. our code in the world | yes |
| Corpus / index | BrowseComp-Plus's corpus (about 100K documents), its prebuilt BM25 Lucene index (HF `Tevatron/browsecomp-plus-indexes` b3f37f70c338, `bm25/`, 2.17 GB with stored raw documents) | the same corpus, its own index build | any |
| Matches the questions | yes: the benchmark's own retriever and settings | yes | — |

So the world is BrowseComp-Plus's server as its README documents it (`--searcher-type bm25 --index-path …`), plus
the transport ODR's client needs. Its defaults: `k` 5 hits, snippets cut to 512 tokens of the Qwen3-0.6B tokenizer,
`get_document` off. FastMCP answers `POST /mcp` with a 307 to `/mcp/`; the MCP client follows it (both exchanges are
in the world log). Protocol: the client offers `2025-11-25`, the server answers `2025-03-26`.

## Where the raw answers are cut (decision 32)

`runs/…/bcp_mcp_server.py` starts the server's own `main()` unchanged and only adds an ASGI middleware (the tap)
that appends every HTTP exchange of the MCP endpoint to the world log: method, path, the MCP headers, the request
body and the whole event-stream answer (`event: message\r\ndata: {…}\r\n\r\n`). Everything from there to the
model's tool message (langchain-mcp-adapters, the MCP client, ODR's `execute_tool_safely`) is harness code, ported in
`world.py`. Every researcher step opens two MCP sessions and lists tools (`get_all_tools` is called twice), so a run's
log holds many `initialize`/`tools/list` exchanges beside the `tools/call`s; the copy checks that every `tools/list`
answer offers the declared `search` tool unchanged (a failed one would change the offered tools: not covered).

## Determinism

BM25 over a fixed Lucene index and a fixed query is deterministic; the tokenizer is pinned (Qwen/Qwen3-0.6B revision
c1899de289a0, `tokenizer.json` sha256 aeb13307…dae4). The copy takes recorded answers by (tool, canonical
arguments), so replay needs neither the index nor Java.

## The static check's stand-in

`--stub-corpus checks/corpus.json` replaces only `pyserini.search.lucene.LuceneSearcher` (two documents with
non-ASCII text and an emoji) and the dense retrievers' imports; BrowseComp-Plus's own searcher class, tools, snippet
tokenizer and FastMCP run as in the recording.
