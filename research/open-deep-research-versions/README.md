# Open Deep Research: sources, versions, how it runs headless

Research for the Mouseion entry `harnesses/open-deep-research/1b7d2e8/` (static rebuild 2026-12-09, Fausth
**0.7.5**). Everything here was read from source offline; ODR's own graph ran only with sockets blocked and an
in-process transport (`checks/odr_side.py`), never against an endpoint.

Start with `graph.md` (the pattern: a supervisor delegating to parallel researchers), then `concurrency.md` (how a
recording of parallel subgraphs is matched).

## The pinned source

| Item | Value |
|---|---|
| Repository | `langchain-ai/open_deep_research` (GitHub), no releases or tags |
| Commit | `1b7d2e80db9faa586165c60e09096dbbfd483a64`, 2025-08-10 11:13:29 −0700 (HEAD of `main` when pinned) |
| Version | `pyproject.toml` 0.0.16 |
| Licence | MIT, "Copyright (c) 2025 LangChain" (`LICENSE`) |
| Language | Python ≥ 3.10; `langgraph.json` says 3.11 |
| Graph | `src/open_deep_research/deep_researcher.py` (`deep_researcher_builder`), with `state.py`, `configuration.py`, `prompts.py`, `utils.py` |
| Legacy | `src/legacy/` (the older multi-agent and workflow graphs): not the entry |

## The locked stack (ODR's own `uv.lock`, `uv sync --frozen`)

| Package | Version | Role |
|---|---|---|
| langgraph | 1.2.9 | the graph, `Command` routing, subgraphs |
| langchain | 1.3.9 | `init_chat_model` (the configurable model) |
| langchain-core | 1.4.8 | messages, `with_retry`, `with_structured_output`, `convert_to_openai_tool`, `get_buffer_string` |
| langchain-openai | 1.1.14 | `ChatOpenAI`: Chat Completions, the body |
| openai | 2.32.0 | `AsyncOpenAI`: headers, retries (`max_retries` 2), `chat.completions.parse` |
| httpx | 0.28.1 | transport |
| langchain-mcp-adapters | 0.2.1 | `MultiServerMCPClient`, MCP tools as LangChain tools |
| mcp | 1.28.1 | the MCP client (streamable HTTP) |
| pydantic | 2.11.5 / 2.13.4 (by marker) | the structured-output models and tool schemas |
| tavily-python | 0.7.5 | ODR's default search: not used (`search_api: none`) |

These versions are what the lock holds at the commit; the commit date and the lock agree (the lock was regenerated
with the commit). `checks/odr-python.sh` builds the same venv for the static check; the run's image installs it.

## Which API, which URL

- **Chat Completions**, not Responses. `ChatOpenAI` 1.1.14 switches to Responses only for built-in tools,
  `reasoning`/`include`/`text` arguments, `use_responses_api=True` or models it knows prefer it; ODR's
  `init_chat_model("openai:kit.glm-5.3-flash", max_tokens=…, api_key=…)` sets none of them.
- **Base URL** from the environment: `ChatOpenAI` passes `base_url=None` unless `OPENAI_API_BASE` is set, and the
  OpenAI SDK then reads `OPENAI_BASE_URL`. So `OPENAI_BASE_URL=http://192.0.2.1:8788/r/<trial>/v1` sends
  every request to `…/v1/chat/completions` on the proxy. With `OPENAI_BASE_URL` set, langchain-openai does not
  turn on `stream_usage` (it would only for the default endpoint), and nothing is streamed: `"stream": false`.
- **Key:** `get_api_key_for_model` reads `OPENAI_API_KEY` (ODR's `GET_API_KEYS_FROM_CONFIG` is off).
- **Model ids:** all four roles `openai:kit.glm-5.3-flash`; the provider prefix is `init_chat_model`'s, the wire
  carries `kit.glm-5.3-flash`.

## Headless start

ODR's own evaluation (`tests/run_evaluate.py`) compiles `deep_researcher_builder` with a `MemorySaver` and calls
`ainvoke({"messages": [{"role": "user", "content": <question>}]}, {"configurable": {"thread_id": …, …}})`, with
`allow_clarification: False`. The run's launcher `runs/2026-12-10-open-deep-research-rec1/odr_run.py` does the same
and writes the world log's `start` and `end` lines (`wrapper.md`). No LangGraph server, no Studio, no LangSmith
(the tracing variables are unset).

## The drivers

`Configuration.from_runnable_config` reads each field **from the environment first** (its upper-case name), then
from `configurable`, then the default. The run sets only `configurable`; the container refuses to start when one of
those variables is set (`container-run.sh`).

| Setting | Default | The run | Why |
|---|---|---|---|
| `allow_clarification` | true | **false** | headless: nobody answers a question (as ODR's own evaluation) |
| `search_api` | tavily | **none** | the world is MCP (`world.md`) |
| `mcp_config` | none | `{url: http://127.0.0.1:8000, tools: [search], auth_required: false}` | BrowseComp-Plus's server in the container |
| `max_concurrent_research_units` | 5 | **3** | a run under ~30 minutes |
| `max_researcher_iterations` | 6 | **3** | same |
| `max_react_tool_calls` | 10 | **5** | same |
| `max_structured_output_retries` | 3 | 3 | |
| `*_model` | openai:gpt-4.1 (and -mini) | `openai:kit.glm-5.3-flash` ×4 | the brief |
| `research_model_max_tokens`, `final_report_model_max_tokens` | 10000 | 10000 | |
| `compression_model_max_tokens` | 8192 | 8192 | |
| `summarization_model` | gpt-4.1-mini | kit model | used only by Tavily's summaries: never called here |
| `mcp_prompt` | none | none | `${MCP_PROMPT}` is "" |

## The task set and BrowseComp-Plus

- **Smoke:** one question of ours about BM25 itself (`runs/…/tasks.json`), answerable from the corpus.
- **Ten BrowseComp-Plus questions** (`texttron/BrowseComp-Plus` 046949032b03, MIT; the Hugging Face dataset
  `Tevatron/browsecomp-plus` at `144cff8e35b5…`, MIT, 830 questions, test split): query ids 244, 413, 481, 502, 513,
  673, 747, 769, 876, 1089, drawn by `random.Random(20261210).sample` from the 830 ids of `topics-qrels/qrel_golds.txt`
  (ids only; no question was read for the choice).
- **Encrypted questions:** the dataset stores `query`, `answer` and the documents XOR-encrypted with a key derived
  from the BrowseComp canary string; BrowseComp-Plus's `scripts_build_index/decrypt_dataset.py` decrypts them. The
  canary asks that the questions never appear as plain text online. So: the questions are decrypted **on the PC at
  run time** (`prepare-tasks.py`, BrowseComp-Plus's own `decrypt_string`), kept outside the repository, and only
  their ids and sha256 hashes are written down. The recordings and world logs contain the question (every request
  carries it): they stay private like every Mouseion recording and must not be published. Answers aren't decrypted
  at all (the run isn't scored).
- DR Tulu 2's repository (allenai/dr-tulu2 9ef5fd0db83c, Apache-2.0) ships BrowseComp-Plus questions in plain text in
  its evaluation data; nothing was taken from there.

## Files here

| File | What |
|---|---|
| `graph.md` | the graph: brief → supervisor ⇄ tools → parallel researchers ⇄ tools → compression → report; exits and limits |
| `concurrency.md` | parallel researchers on the wire; how a recording is split into threads and replayed |
| `prompt-assembly.md` | each stage's messages, what fills each prompt; the prompt files |
| `request-assembly.md` | the body, key order, headers, structured output, retries per stage |
| `tool-results.md` | think_tool, ConductResearch, ResearchComplete, the MCP search's blocks, errors |
| `side-calls.md` | clarification, the summarization model, retries, the brief's structured-output retry |
| `compaction.md` | token-limit handling (compression's trim, the report's truncation) |
| `memory.md` | none across runs; notes within a run |
| `world.md` | the search world: BrowseComp-Plus's MCP server, its index, the tap; why not DR Tulu 2's |
| `wrapper.md` | the run's container and launchers |
| `system-prompt-1b7d2e8-*.txt`, `user-prompt-1b7d2e8-*.txt` | the texts as sent in the static check's `main` and `clarify` scenarios (date Wed Dec 9, 2026; topics of the scenario) |
| `tools-1b7d2e8.json` | the supervisor's and the researcher's tools and the two response formats, as sent |
| `example-request-1b7d2e8-*.json`, `example-headers-1b7d2e8.json` | sample bodies (system prompt and tools elided) and headers (no key: the check's key is a dummy and the recorder drops `authorization`) |
