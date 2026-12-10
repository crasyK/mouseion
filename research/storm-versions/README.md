# STORM / Co-STORM 1.1.1: research

Specialized round 2, batch 3 (decision 35): the deep-research entry. STORM writes a Wikipedia-style article: it finds
perspectives (personas), simulates one conversation per persona between a question-asking writer and a
retrieval-backed expert, drafts and refines an outline, writes each section from retrieved snippets, then a lead.

| | |
|---|---|
| Source | github.com/stanford-oval/storm (no tag for 1.1.1; the version bump is near `e999204`, 2025-09-30) |
| Release used | PyPI `knowledge-storm` 1.1.1, uploaded 2025-09-29 22:34 UTC: sdist `knowledge_storm-1.1.1.tar.gz` sha256 `68a112e2183324ccc8c6ffa5ab88bc0f810ab5425d84154f5f85f181d8a60c57`, wheel sha256 `85e9ca115463bfe0731620d7b95b630b7509ba3b665e6e02d90b7fb7baef13d2` |
| Licence | MIT, Copyright (c) 2024 Stanford Open Virtual Assistant Lab; dspy-ai MIT (Stanford Future Data Systems) |
| Model access | `knowledge_storm.lm.LitellmModel` (STORM's own LM class over `litellm.completion`), `api_base` = the OpenAI-compatible base URL (the survey's "LiteLLM api_base") |
| Retrieval | `knowledge_storm.rm.VectorRM` over a local Qdrant store (the world: FreshWiki, below) |
| Python | 3.11.15 (`python:3.11.15-slim-bookworm`); requires-python >=3.10 |
| Dependencies | resolved as of STORM's release day (uv `--exclude-newer 2025-09-30`): dspy-ai 2.4.9, litellm 1.77.5, openai 1.109.1, httpx 0.28.1, qdrant-client 1.15.1, langchain-qdrant 0.2.1, sentence-transformers 5.1.1, transformers 4.56.2, torch 2.7.0+cpu (`runs/2026-12-10-storm-rec1/requirements-lock-py311.txt`, hashed) |
| Driver | `runs/2026-12-10-storm-rec1/mouseion_storm.py`: the README's API example verbatim plus observers that log the world (no request is touched) |

Why the release-day lock: with today's resolution (qdrant-client 1.20) STORM 1.1.1's VectorRM fails
(`QdrantClient.search` was removed) and its vector-store builder can't import `qdrant_client.Document`. The lock is
what a user installing STORM 1.1.1 on its release day got. The builder still needs a one-line shim (LangChain's
`Document` in place of qdrant-client's), applied only to building the corpus, never on the request path.

## Files

| File | What |
|---|---|
| `prompt-assembly.md` | the predictors, their signatures, dspy 2.4.9's legacy template, extensions |
| `request-assembly.md`, `example-request-1.1.1.json`, `example-extension-request-1.1.1.json`, `example-headers-1.1.1.json` | the body, key order, parameters per role, headers, resends |
| `side-calls.md` | everything else: Wikipedia fetches, the embeddings, the caches |
| `concurrency.md` | the threads and the hash-ordered sets, and how the world log carries them |
| `world.md` | the corpus (FreshWiki), the tasks, the sandbox |
| `tool-results.md`, `compaction.md`, `memory.md` | none: STORM has no tools, no compaction, no memory between runs (one paragraph each) |

## How it was studied

The installed 1.1.1 package was read (`storm_wiki/engine.py`, `modules/*.py`, `lm.py`, `rm.py`, `interface.py`,
`utils.py`), with dspy 2.4.9's `dsp/templates/template_v2.py` and `dsp/primitives/predict.py`. Then STORM itself was
run against a scripted stub through Mouseion's test recorder with sockets blocked
(`harnesses/storm/1.1.1/checks/`): eight scenarios covering extensions, resends, null replies, an empty outline and
identical requests. Every claim below was checked against those bytes.

## Co-STORM

Not rebuilt. Co-STORM (`collaborative_storm/`) is a separate engine (a moderator, experts, a mind map, a discourse
loop driven by the user's turns); the round asks for it optionally. STORM's article pipeline is the entry.
