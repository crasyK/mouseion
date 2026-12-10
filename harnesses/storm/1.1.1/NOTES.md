# STORM 1.1.1

> **Licence and attribution.** This entry is derived from STORM (Stanford OVAL) 1.1.1 (MIT; Copyright (c) 2024 Stanford Open Virtual Assistant Lab). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Specialized round 2, batch 3 (decision 35): the deep-research entry. STORM (knowledge-storm 1.1.1, Stanford OVAL)
writes a Wikipedia-style article with a **pipeline of dspy predictor calls**, not an agent loop: personas, simulated
writer–expert conversations over a retriever, an outline, sections, a lead. Rebuild on Fausth **0.7.5**,
2026-12-10. Research: `research/storm-versions/` (start with `prompt-assembly.md`). Run:
`runs/2026-12-10-storm-rec1/`. Co-STORM is not rebuilt (research README).

```
# the static check (STORM's Python: a 3.11 venv from runs/2026-12-10-storm-rec1/requirements-lock-py311.txt; an HF
# cache with BAAI/bge-m3 and paraphrase-MiniLM-L6-v2; a vector store from `mouseion_storm.py build-corpus`)
HF_HOME=<hf> .venv/bin/python harnesses/storm/1.1.1/checks/first_check.py <storm python> <vector store> <scratch>
# replay a recording with its world log
.venv/bin/python harnesses/storm/1.1.1/run.py replay <recording.jsonl> --world <world.jsonl>
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/first_check.py`, 12 lines): 8 scenarios run through **STORM's own code**
  (sockets blocked but the stub's and Wikipedia's, which fail; `checks/storm_side.py`, `checks/storm_stub.py`) replay
  token- and wire-identical with every request byte-identical: three personas over three turns (35 requests);
  extensions once, twice and with a field left `""`; a 500 and a 429 resent by the SDK; resends used up in
  answer_question (the expert's sorry answer); null content in answer_question (sorry) and in write_lead (the run
  raises); an outline without sections; three identical personas (identical requests: 22–26 sent across runs,
  the rest served by STORM's cache, as the threads race). `signatures.yaml` is what `checks/build_yaml.py` makes from STORM's classes; a one-byte change in a request,
  a search result and a section hash of the world log is each caught.
- **Recorded** 2026-12-10 on OpenRouter (`z-ai/glm-5.3-flash`): a smoke at the example's limits × 8 (STORM raised on a
  null reply), a smoke and 10 FreshWiki topics at 32,000 tokens per role (8 articles; 2 raised on a null reply), 588
  requests. **12 of 12 recordings token- and wire-identical**, every request byte-identical (`tools/verify.py --run
  storm-rec1`; `runs/2026-12-10-storm-rec1/README.md`). Spend $0.68.
- `live` is not built: STORM's world (the vector store, two local encoders, threads) is the launcher itself.

## What STORM sends

One non-streamed Chat Completions request per predictor call through its `LitellmModel` → LiteLLM 1.77.5 → the
OpenAI SDK 1.109.1 (sync): `{"messages":[{"role":"user","content":PROMPT}],"model":M,"max_tokens":N,
"temperature":1.0,"top_p":0.9}`, compact JSON, raw UTF-8; an extension adds `"n":1` and `"temperature":0.0` with
`max_tokens` halved (at least 75). No system message, no tools, no reasoning setting. A trial of the recording run
makes about 30–60 requests.

## How it maps to Fausth

| STORM | Fausth 0.7.5 | Runner |
|---|---|---|
| one predictor call (`dspy.Predict` / `ChainOfThought`) | one engine run; its user message is the predictor's name (never sent) | `Storm.predict` → `Call(Host)` |
| the signature (instructions, fields, prefixes) | the `predict` hook's `with` (`signatures.yaml`, `checks/build_yaml.py`) | — |
| dspy's TemplateV2 rendering | `pre_request` hook `predict` → `replace_context {messages: [user]}` | `dsp_template.Template` (gap 1) |
| `extract` and `_generate`'s completeness check | `post_response` hook `parse` → `allow`, or `retry {request: {max_tokens}}` | `Call.call` (gap 1) |
| the extension's `n: 1`, `temperature: 0.0`; each role's `max_tokens` | — (§9.5: sampling is the host's) | `wire.body` (gap 3) |
| null content → `AttributeError`, dspy's assert | `post_response` `end` | `CallFailed` |
| the pipeline: personas, conversations, outline, sections, lead | — | `Storm`, `storm_text.py` (gap 2) |
| the SDK's resends | `attempts` in the log | `Pool.send` (gap 4) |
| lru_cache + LiteLLM disk cache | — | `Pool.cache` (gap 5) |
| threads, `list(set(...))` orders, encoder rankings | — | the world log; content-matched replay (gap 6) |
| Wikipedia fetches for the personas | — | the world log (gap 7) |

Runner code: `storm_text.py` 455 lines (STORM's text processing, information table, article), `run.py` 610 (pool,
world, host, pipeline, replay), `dsp_template.py` 134, `wire.py` 82.

## Gaps: where Fausth and STORM part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **dspy's template.** Fields with prefixes and separators, the guidelines block, layout rules, value formatting; the reply split back into fields | the hook's `with` holds the data; the handler renders and extracts (`dsp_template.py`) | yes |
| 2 | **A program of calls.** Which predictor runs when, its inputs from earlier outputs (persona lines, history windows, query lines, info blocks, outline cleanup, citations, the article tree) | host (`Storm`, `storm_text.py`) | yes |
| 3 | **Sampling per call.** Five roles' `max_tokens`; an extension's `n: 1`, `temperature: 0.0` | host (`WireConfig`, the `parse` handler's flag); `max_tokens` of an extension through the `retry`'s `request` | yes |
| 4 | **Resends.** The OpenAI SDK's 2 retries on 408/409/429/5xx/no answer with `x-stainless-retry-count` | host, `attempt` entries | yes (static: 500, 429, 502×3) |
| 5 | **The request cache.** An identical request is answered from STORM's caches, not sent | host (`Pool.cache`) | yes (static: `same-personas`) |
| 6 | **Threads and hash orders.** Conversations and sections run concurrently; `as_completed` and `list(set(...))` decide what later prompts hold | the world log's `conversations`, `retrieve`, `rank`, `section`; requests matched by content, each thread's and stage's order checked | yes |
| 7 | **Wikipedia fetches.** The related-topics answer's URLs are fetched for the personas | the world log; every fetch fails in the sandbox; a page that answered isn't rebuilt (`NotCovered`) | the failing path |

## For the user

- **max_tokens × 8.** The example script's per-role limits (500/500/400/700/4000) are too small for a reasoning
  model; the run sends them times eight (4000/4000/3200/5600/32000). STORM itself has no reasoning setting. The
  alternative is the example's limits as they are (many cut replies, extensions everywhere). Conservative reading
  taken: STORM's own setting scaled, nothing else changed.
- **Release-day dependencies.** Installed today, STORM 1.1.1's VectorRM doesn't run (qdrant-client 1.20 removed
  `search`); the run uses the resolution of 2025-09-30. The corpus builder still needs a one-line shim
  (`qdrant_client.Document`), off the request path.
- **The topic's own article is in the corpus** (FreshWiki's 100 articles are the corpus and the topics come from it),
  as STORM's VectorRM example does; `exclude_urls` is a no-op in VectorRM. The alternative, leaving each topic's
  article out, needs one store per topic.
- **Wikipedia fetches blocked.** The sandbox (no egress) makes every persona example "N/A"; allowing Wikipedia would
  make the world live.
- **Co-STORM** not rebuilt (optional in the round).

## Licences

STORM: MIT License, Copyright (c) 2024 Stanford Open Virtual Assistant Lab. dspy: MIT License, Copyright (c) 2023
Stanford Future Data Systems. FreshWiki: Wikipedia text, CC BY-SA 4.0 (the corpus is built in the image, not
committed). `storm_text.py`, `dsp_template.py`, `signatures.yaml` are ported from them under their licences.
