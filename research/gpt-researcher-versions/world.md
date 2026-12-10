# GPT-Researcher 3.8.0: the world

## The choice

GPT-Researcher searches the web through retrievers (Tavily by default; also SearXNG, DuckDuckGo, …, and `custom`)
and scrapes the pages it finds. Mouseion wants a fixed world, so the recording uses **GPT-Researcher's own custom
retriever** (`retrievers/custom/custom.py`): `GET $RETRIEVER_ENDPOINT?query=<query>` must answer a JSON list of
`{"url": …, "raw_content": …}`. Behind it sits **BrowseComp-Plus's own BM25 search** (commit `046949032b03`, its
`search` tool from `searcher/tools.py`, k 5, snippets cut to 512 Qwen3 tokens), the same world as Open Deep
Research's pilot (`research/open-deep-research-versions/world.md`), over the same prebuilt Lucene index.

`runs/2026-12-10-gpt-researcher-rec1/bcp_retriever_server.py` imports BrowseComp-Plus's searcher and tool unchanged,
captures the `search` tool through a stand-in for FastMCP's `register_tools`, and serves it on 127.0.0.1:8000 as the
custom retriever's contract wants: each hit becomes `{"url": "https://browsecomp-plus.invalid/doc/<docid>",
"raw_content": <the snippet>}` (the index stores no URLs; `.invalid` can't resolve). SearXNG (the alternative the
brief named) was not needed.

## What this changes against a web run

- **No scraping:** the custom retriever says `requires_scraping` false, so `raw_content` is the page. Pages are
  BrowseComp-Plus's 512-token snippets, not whole documents (ODR's agent sees the same snippets).
- **No duplicate removal:** a document found by two queries is used twice (GPT-Researcher's `visited_urls` applies
  to scraped URLs only).
- **No embeddings:** the default `CONTEXT_FILTER=auto` is the keyword (BM25) filter when `TYPESAFE_API_KEY` is unset,
  so `research_report` never builds or calls an embedding model (`flow.md` step 4). The brief's embedding question
  doesn't arise; `EMBEDDING` keeps its default and is never used.
- **Searches in parallel:** the sub-queries' searches run concurrently. The server is single-threaded and logs each
  exchange; the rebuild matches searches **by query text**, not by order (`run.World.take`).

## The world log

`<trial>/mouseion-world.jsonl`, one JSON object per line:

| kind | Written by | Fields |
|---|---|---|
| `start` | `gptr_run.py` | `ts`, `date_utc`, `date_local`, `question`, `report_type`, `settings`, `versions` |
| `search` | `bcp_retriever_server.py` | `seq`, `ts`, `method`, `path` (with the query), `status`, `resp_headers`, `resp_text` (the exact bytes GPT-Researcher read), `ts_end` |
| `end` | `gptr_run.py` | `error`, `agent`, `role`, `context`, `report` |

The replay feeds the copy each search's `resp_text`, and checks that the copy's context and report equal the
`end` line's.
