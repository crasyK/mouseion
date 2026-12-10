# GPT-Researcher: versions and sources (2026-12-10)

| Item | Value |
|---|---|
| Project | assafelovic/gpt-researcher, "an LLM based autonomous agent that conducts deep research on any given topic" |
| Pin | release **v3.8.0** (survey pin, 2026-11-09) = PyPI `gpt-researcher` **0.17.0**, commit `597a99e2ef879606229754ec0d575a89eb587464` |
| Licence | Apache License 2.0 (the repository's `LICENSE`; `pyproject.toml` says MIT, the licence file governs). Prompts ported into the harness files with attribution (`harnesses/gpt-researcher/3.8.0/NOTES.md`, "Licence") |
| Lock | none shipped. The recording image installs 0.17.0 against `runs/2026-12-10-gpt-researcher-rec1/constraints.txt`, a uv resolution with `--exclude-newer 2026-12-10` (langchain-openai 1.8.8, openai 3.66.0 over httpx2, langchain-text-splitters 1.2.0, json-repair 0.64.10, tiktoken 0.14.0) |
| Python | CPython 3.12.13 (`python:3.12.13-slim-bookworm`) |
| Usage copied | the README's "PIP package" example: `GPTResearcher(query, report_type="research_report")`, `await conduct_research()`, `await write_report()` (`runs/…/gptr_run.py`) |

## Files here

| File | What |
|---|---|
| `flow.md` | what `research_report` does, step by step, with source lines: the three model requests, the searches, the context selection, retries and fallbacks |
| `request-assembly.md` | how each request's body and headers are made (LangChain → OpenAI SDK), and what is not sent |
| `world.md` | the world: GPT-Researcher's custom retriever over BrowseComp-Plus's BM25 search; why no embeddings, scraping or reasoning effort |
| `wrapper.md` | the container, the sandbox and what the world log holds |
| `example-request-3.8.0-{agent,queries,report}.json`, `example-headers-3.8.0.json` | the three requests of the static check's `main` scenario (a stand-in corpus, not BrowseComp-Plus), headers of the first |

## Not in this harness

- **Side calls:** none. `research_report` sends exactly three model requests (more only on retries); no title,
  summary or embedding calls. Costs are logged locally (`add_costs`), not requested.
- **Compaction, memory:** none. Each request is built fresh from the question, the searches and the context; there
  is no conversation and no state between runs. The context is cut by GPT-Researcher's keyword filter and by
  `MAX_CONTENT_CHARS` (50,000 per page), not by token counting of the prompt.
- **Tools:** the model gets no tools; searches are made by GPT-Researcher's code, not chosen by the model (except
  the sub-query texts the model writes).
- **Other report types** (`deep_research`, `detailed_report`, `resource_report`, …), MCP retrievers, image
  generation, the web UI and the multi-agent example: not used, not rebuilt.
