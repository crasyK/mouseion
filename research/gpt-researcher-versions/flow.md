# GPT-Researcher 3.8.0: what `research_report` does

Paths are in the v3.8.0 tree (`gpt_researcher/…`). Settings are the defaults of `config/variables/default.py` plus
the run's environment (`runs/2026-12-10-gpt-researcher-rec1/gptr_run.py`: `RETRIEVER=custom`, the three LLMs
`openai:z-ai/glm-5.3-flash`). The rebuild's names for each step are in brackets.

## 1. Choose the agent (request 1) [`agent` hook, `agent.yaml`]

`agent.py` `conduct_research` → `actions/agent_creator.py` `choose_agent`: one request to the **SMART** model,
system = `auto_agent_instructions()` (a fixed prompt with three examples), user = `task: <query>`, temperature
0.15, `max_completion_tokens` 4000 (`choose_agent` passes no limit, so `create_chat_completion`'s default
`max_tokens=4000` applies). Not streamed.

The answer is parsed with `json_repair.loads`; on failure `handle_json_error` tries `json_repair` again, then a
regex for the first `{…}`, then gives the default agent (`Default Agent`, `You are an AI critical thinker research
assistant…`). The answer's `server` and `agent_role_prompt` become `agent` and `role`. [`gptr.choose_agent`; only
the shapes in `checks/port_check.py` are covered, others stop the replay as not covered.]

## 2. The first search [`search` hook]

`skills/researcher.py` `_get_context_by_web_search(query)`: `actions/query_processing.py` `get_search_results`
with the **first** retriever (here `CustomRetriever`, `retrievers/custom/custom.py`: `GET RETRIEVER_ENDPOINT?query=…`,
the JSON list of `{url, raw_content}`).

## 3. The sub-queries (request 2) [`queries` hook, `queries.yaml`]

`plan_research_outline` → `generate_sub_queries`: one request to the **STRATEGIC** model, a single user message
`generate_search_queries_prompt(query, parent_query, report_type, max_iterations=3, context=<step 2's results>)`.
The context is the Python `repr` of the result list (`Context: [{'url': …, 'raw_content': …}]`); with no results the
paragraph is left out (a `${if}` line block in the file). Temperature 0.4, no output limit. Not streamed.

Fallbacks (not covered by the rebuild, gap 7): an exception → the same with `max_tokens=STRATEGIC_TOKEN_LIMIT`
(8000); a second exception → the SMART model with `max_tokens=SMART_TOKEN_LIMIT` and `temperature` 0.35.

The answer: `json_repair.loads`, then `_normalize_sub_queries` (a list of strings; a dict's values; one string; …).
The query itself is appended.

## 4. The research

For each sub-query, in parallel (`asyncio.gather` over `_process_sub_query`): a search through every retriever
(here one), then the pages' `raw_content` go to the context manager (`skills/context_manager.py`
`get_similar_content_by_query`). The custom retriever needs no scraping (`requires_scraping` false), so its content
is used as given, and `visited_urls` doesn't drop repeats.

**Context selection** (`CONTEXT_FILTER=auto`): with no `TYPESAFE_API_KEY` it is `keyword`, so the pages go to
`context/compression.py`'s lexical path, no embeddings:

- if the pages' total characters < 8000 and there are at most 10 pages: `pretty_print_docs` of them as they are
  (`Source: <url>\nTitle: …\nContent: …`, joined with `\n`);
- else `RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)` over each page (cut to
  `MAX_CONTENT_CHARS` 50,000), BM25 over the chunks (k1 1.5, b 0.75, a simple lowercase word tokenizer), keep chunks
  scoring at least half the best score, at most 25, in score order, `pretty_print_docs`.

The first search's context (step 2) is kept unstripped, each sub-query's is stripped; the non-empty parts are
joined with a space into `context`. [`gptr.research_context`, `gptr.select_context`; differential test
`checks/port_check.py`.]

## 5. The report (request 3) [`harness.yaml`'s own request]

`agent.py` `write_report` → `skills/writer.py` → `actions/report_generation.py` `generate_report`: if the context is
blank, GPT-Researcher's fixed abstention text, no request [`report` hook `deny`]. Else one request to the **SMART**
model: system = the agent's role prompt from step 1, user = `generate_report_prompt(query, context, …,
report_format="apa", total_words=1200, tone=Objective, language=english)` with today's date
(`date.today()`, local), streamed with usage, `max_completion_tokens` 12000 (`SMART_TOKEN_LIMIT`), temperature
0.35.

Fallback (gap 7): an exception → the same request with the role prompt merged into the user message.

## Retries (all three requests)

`utils/llm.py` `create_chat_completion`: up to 10 attempts when the call raises or the answer is empty, sleeping
`min(2^(n-1), 8)` s between them. Under it, the OpenAI SDK re-sends a failed HTTP request up to 2 times
(`x-stainless-retry-count`). Above it, `GenericLLMProvider._await_llm_response` puts `asyncio.timeout(LLM_TIMEOUT)`
(300 s) around each wait: the whole answer when not streamed, each chunk when streamed; a late answer is a
`TimeoutError`, one of the ten attempts. [`retry` hook (`post_response`), `Replay.answered` for the SDK's re-sends,
`wire.timed_out` for the deadline.]

## Dates

Two dates: the sub-query prompt's `datetime.now(timezone.utc).strftime('%B %d, %Y')`, the report prompt's
`date.today()` (`YYYY-MM-DD`, local time). `gptr_run.py` logs both in the world log's start line
(`DATE_UTC`, `DATE_LOCAL`).
