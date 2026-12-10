# STORM 1.1.1: side calls

No model request besides the predictors'. Other effects:

- **Wikipedia fetches.** `persona_generator.get_wiki_page_title_and_toc` does `requests.get(url)` for every line of
  the related-topics answer that contains `http`, and parses the page's title and headings (BeautifulSoup) as
  "inspiration" for the personas. A failure is logged and skipped; with none, the examples are "N/A". In the sandbox
  every fetch fails (no DNS), as in every scenario; the world log records each attempt (`fetch`).
- **Embeddings.** VectorRM embeds each query with BAAI/bge-m3 (HuggingFace, CPU) and searches the local Qdrant store;
  the section step embeds the collected snippets and the section's outline queries with
  sentence-transformers/paraphrase-MiniLM-L6-v2 and ranks by cosine similarity (numpy argsort). Both are the world
  (`search`, `rank` entries): local models, no request.
- **Caches.** `LitellmModel` sits behind `functools.lru_cache` (3,000 entries, keyed by the request's ujson) and
  LiteLLM's disk cache in `~/.storm_local_cache` (STORM sets `litellm.cache` at import). A request identical to one
  answered before is not sent, in the same process and across processes sharing a HOME (found while building: a
  second run sent no persona requests). Each trial is a new container, so only repeats within a trial are served;
  two threads missing the cache at once both send (scenario `same-personas`: of 32 calls, 22 to 26 sent across runs, the rest served).
- **Output files.** `results/<topic>/`: conversation_log.json, raw_search_results.json, direct_gen_outline.txt,
  storm_gen_outline.txt, storm_gen_article.txt, url_to_info.json, storm_gen_article_polished.txt, run_config.json,
  llm_call_history.jsonl. None is read back.
