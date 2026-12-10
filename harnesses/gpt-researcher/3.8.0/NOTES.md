# GPT-Researcher 3.8.0

> **Licence and attribution.** This entry is derived from GPT-Researcher 3.8.0 (Apache-2.0; © the GPT-Researcher authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

assafelovic/gpt-researcher release v3.8.0 (survey pin, 2026-11-09) = PyPI `gpt-researcher` 0.17.0, commit
`597a99e2ef879606229754ec0d575a89eb587464`, Apache License 2.0: the deep-research library, **three model requests
around program-made searches: choose an agent (role prompt), write sub-queries, search each and keep the best
chunks by keyword, write the report.** `research_report`, as its README's PIP example runs it. Rebuild on Fausth
**0.7.5**, 2026-12-10 (specialized round 2, batch 3, decision 35). Research: `research/gpt-researcher-versions/`
(start with `flow.md`). Run: `runs/2026-12-10-gpt-researcher-rec1/`.

```
# GPT-Researcher's Python: checks/gptr-python.sh <dir>; BrowseComp-Plus's: ../../open-deep-research/1b7d2e8/checks/bcp-python.sh
.venv/bin/python -I harnesses/gpt-researcher/3.8.0/checks/first_check.py \
    <gptr python> <bcp python> <bcp checkout> <qwen3 tokenizer dir> <scratch dir>
# replay a recording with its world log
.venv/bin/python harnesses/gpt-researcher/3.8.0/run.py replay <recording.jsonl> --world <mouseion-world.jsonl>
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/first_check.py`, 13 lines). The three harness files are what
  `checks/build_yaml.py` makes from GPT-Researcher's own prompt functions, byte for byte. `checks/port_check.py`
  compares the runner's ports with GPT-Researcher's code: the text splitter on 412 texts, `select_context` on 40 page
  sets, the answer parsing (json_repair, `choose_agent`, the sub-queries) on 21 answers (18 covered and equal, 3
  refused as not covered). Three scenarios (`checks/scenarios.py`) run through **GPT-Researcher itself** (sockets
  blocked except loopback; the SDK's requests answered in process, `checks/gptr_side.py`) with **BrowseComp-Plus's
  own search** over a stand-in corpus: `main` 3 of 3 requests byte-identical (fenced agent JSON, a list of
  sub-queries, a long document through the keyword filter, the streamed report), `retries` 6 of 6 (an empty agent
  answer asked again, a 500 the SDK re-sends, sub-queries as a dict, an empty report answer asked again), `no_results`
  2 of 2 (no JSON → default agent, empty searches → the abstention text, no report request), `report_fallback` 14 of
  14 (ten empty reports, then generate_report's fallback as one user message), `report_fails` 22 of 22 (the fallback
  fails too: GPT-Researcher's error, no report). A one-byte change in a request, a search answer and the run's date
  is each caught; a recording with an answer abandoned at the 300 s deadline replays identical, the same answer kept
  is caught.
- **Recorded 2026-12-10** (`runs/2026-12-10-gpt-researcher-rec1/`): smoke + 10 BrowseComp-Plus questions on
  OpenRouter (`z-ai/glm-5.3-flash`), 107 requests. **11 of 11 replay as expected** (`tools/verify.py --run
  gpt-researcher`): 10 TOKEN- and WIRE-IDENTICAL with context, role and report equal to GPT-Researcher's; bcp-1089,
  cut by the run's 30-minute trial limit, identical as far as recorded. Every request byte-identical. The recordings
  brought two behaviours the static check hadn't: GPT-Researcher's 300 s deadline (gap 12) and the report's
  fallback (gap 7), both now in the copy and the static check.
- `live` exists with every search empty (Mouseion never runs a live world from its runners); never run.

## What GPT-Researcher sends

Three `POST $OPENAI_BASE_URL/chat/completions` by `AsyncOpenAI` 3.66.0 through langchain-openai 1.8.8, one after
another (`research/gpt-researcher-versions/request-assembly.md`):

1. **agent**: system `auto_agent_instructions()`, user `task: <query>`; `max_completion_tokens` 4000, temperature
   0.15, not streamed;
2. **queries**: one user message, the search-queries prompt with the first search's results as their Python repr;
   no limit, temperature 0.4, not streamed;
3. **report**: system = the agent's role prompt, user = the report prompt with the research context;
   streamed with usage, `max_completion_tokens` 12000, temperature 0.35.

Between 2 and 3, searches for each sub-query and the query run in parallel; their pages are cut to chunks and
filtered by BM25 (`flow.md` step 4). No tools, no reasoning effort, nothing of an answer goes back except as text in
a later prompt.

## How it maps to Fausth

| GPT-Researcher | Fausth 0.7.5 | Runner |
|---|---|---|
| the report request | `harness.yaml`: `prompt: "${AGENT_ROLE_PROMPT}"` (a host value refreshed per request), `request.max_tokens` 12000, the question replaced by the report prompt | `wire.body` (stream, temperature) |
| `choose_agent` | `agent` hook (`user_prompt`) launches `agent.yaml` (§13.1) on `task: ${QUESTION}` | `Gptr.agent_answer` (`gptr.choose_agent`: json_repair subset, regex, default agent) |
| the first search | `search` hook (`user_prompt`) | `Gptr.search` (the world log) |
| sub-queries and research | `queries` hook launches `queries.yaml` on the prompt (`${if SEARCH_RESULTS}` block), then the host searches and selects | `Gptr.research` (`gptr.sub_queries`, `gptr.research_context`) |
| write_report's empty-context guard | `report` hook: `deny` with the abstention text, else `replace` with the report prompt | `gptr_report` |
| create_chat_completion's 10 attempts | `retry` hook (`post_response`, `attempts` 10) in all three files | `Gptr.retry` |
| SDK re-sends | — | `Replay.answered` |
| dates | host values `DATE_UTC`, `DATE_LOCAL` from the world log | `Gptr.host_values` |

Runner code: `run.py` 384 lines (about 120 for the `Gptr` host, the rest replay and checks), `gptr.py` 344 (ports of
GPT-Researcher's steps: answer parsing, the retriever's answer, the splitter, BM25, the context), `wire.py` 96.

## Gaps: where Fausth and GPT-Researcher part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **A pipeline of model stages** (agent → queries → report), each answer parsed into the next prompt. Launched runs from `user_prompt` hooks; the final stage is the file's own request | hooks + host handlers | yes |
| 2 | `stream: true` with `stream_options` for one stage, `max_completion_tokens`, `x-stainless-raw-response` on the non-streamed ones | wire | yes |
| 3 | **Temperature per stage** (0.15, 0.4, 0.35): not in 0.7.5's `request` | wire (`wire.STAGES`) | yes (SPEC-DIFF G1) |
| 4 | **Searches made by the program, not the model** (GPT-Researcher's custom retriever over BrowseComp-Plus): the sub-queries' searches (and the query's own) are calls of the queries run's reply: its `searches` hook answers `allow` with a `call` of `search` (`offered: false`) for each, logged with their results and not rendered (Fausth 0.7.7). The first search, made before any reply, stays in the `search` hook's binding, out of the log; the world log has every search | `call` on `post_response` (0.7.7); host (`Gptr.search`, world log) | yes (SPEC-DIFF G3) |
| 5 | **Reading a free-text answer as JSON** (json_repair, regex, `_normalize_sub_queries`, a default) | host (`gptr.loads`, a covered subset) | partly: other shapes refused |
| 6 | **Context selection over the world's pages** (splitter, BM25, threshold, `pretty_print_docs`) | host (`gptr.select_context`) | yes |
| 7 | **Fallbacks with a changed request** after ten failed attempts: the report again as one user message (role prompt, then the report prompt), ten attempts of its own; the sub-queries again with `max_tokens` 8000, then the SMART model at 0.35 | report: `retry` with `replace_context {system: "", messages: [user]}` (reached in bcp-513); sub-queries: — | report yes; sub-queries no (SPEC-DIFF G2) |
| 8 | The system prompt is a launched run's parsed answer (a host value refreshed per request); an empty role prompt | host value | yes; empty: refused |
| 9 | Two date formats from two clocks (UTC for the sub-query prompt, local for the report) | host values from the world log | yes unless midnight between them |
| 10 | Parallel searches: matched by query text, not arrival | `World.take` | yes |
| 11 | `stream` with a websocket (one attempt instead of ten) | — | not used headless |
| 12 | **GPT-Researcher's own deadline** (`LLM_TIMEOUT` 300 s, `asyncio.timeout` around each wait): an answer it waited for longer is dropped as a failure though the proxy records it whole. The deadline starts before the HTTP send (≈23 s before the proxy sees it here), so the replay decides by evidence: a later request that reached the proxy before the answer ended means GPT-Researcher gave up; latency only for a run's last request, not covered between 240 and 320 s | host (`wire.timed_out`, `Replay`): the failure read from the recording | yes (bcp-413, bcp-481, bcp-1089; SPEC-DIFF G4) |

## For the user

The conservative option of each is what the files do.

1. **Embeddings: none needed.** GPT-Researcher's default context filter (`auto`) is a local keyword (BM25) filter
   unless a Typesafe key is set, so `research_report` never calls an embedding model. Neither OpenRouter nor a local
   embedding model is used. With `CONTEXT_FILTER=embedding` it would need one (OpenRouter serves embeddings for some
   models; not checked). Recommendation: the default.
2. **World: BrowseComp-Plus's BM25 search as GPT-Researcher's custom retriever**, the same index and questions as
   Open Deep Research; pages are BrowseComp-Plus's 512-token snippets (no scraping), URLs synthetic
   (`https://browsecomp-plus.invalid/doc/<docid>`), k 5. Alternatives: full documents (BrowseComp-Plus's
   `get_document`) as `raw_content`, or local SearXNG with live pages (not fixed). Recommendation: as built.
3. **`research_report`** (GPT-Researcher's default report type) rather than `deep_research` (a tree of research
   rounds, many more requests). Recommendation: as built; `deep_research` could be a second entry.
4. **No reasoning effort.** GPT-Researcher sends `reasoning_effort` only for the OpenAI models it lists; decision 34's
   "high" would need `LLM_KWARGS`, a setting change. Recorded without, as Open Deep Research. Output limits are
   GPT-Researcher's defaults (4000 for the agent, none for the sub-queries, 12000 for the report). With them GLM
   often spends the whole limit on reasoning: 39 of 46 agent answers came back empty (three runs ended up with the
   default agent), some reports too, and sub-query answers ran past GPT-Researcher's 300 s deadline (one run cut by
   our 30-minute limit). Raising the limits or setting an effort (`LLM_KWARGS`) would change GPT-Researcher's
   settings: the user's call; recorded as it behaves by default.
5. **Temperatures** are GPT-Researcher's (the agent 0.15, the strategic sub-queries 0.4, the report 0.35); they live
   in the wire until Fausth's `request` has a temperature (SPEC-DIFF G1).
6. **The questions** go through OpenRouter (as for Open Deep Research's main run); the recordings stay local, docs
   have hashes only.

## Licence

GPT-Researcher is licensed under the Apache License 2.0 (its repository's `LICENSE`; Copyright Assaf Elovic and
contributors). The harness files' prompt texts and the ports in `gptr.py`, `wire.py` and `run.py` are derived from
it (and from langchain-text-splitters' `RecursiveCharacterTextSplitter`, MIT): changed by Mouseion, 2026-12-10, into
Fausth files and a Python runner. The licence: http://www.apache.org/licenses/LICENSE-2.0.
