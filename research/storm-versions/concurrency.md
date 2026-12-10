# STORM 1.1.1: threads and hash orders

What makes STORM's requests come in no fixed order, and what decides content:

| Where | What | Reaches a request? | World log |
|---|---|---|---|
| `_run_conversation` | one thread per persona (ThreadPoolExecutor, max_thread_num); results in `as_completed` order | yes: the outline's conversation text and the information table | `conversations.order` |
| `Retriever.retrieve` | `executor.map` over the queries: order kept | — | — |
| TopicExpert | `list(set(queries))`: Python's string hash (PYTHONHASHSEED) | yes: the expert's info numbering | `retrieve.queries` |
| StormInformationTable | each URL's snippets `list(set(...))` | yes: section info | `conversations.url_snippets` |
| `retrieve_information` | MiniLM + argsort; per URL a `set` of snippets | yes: section info | `rank` (top, out) |
| `generate_article` | one thread per section; `as_completed` order | no (post_processing renumbers citations by position) | `section` (hash) |
| `remove_uncompleted_sentences_with_citations` | `list(set(...))` then sorted | no | — |
| VectorRM scores | bge-m3 in threads: the last float bits vary | no (STORM drops the score) | `search.results[].score` |

Python's string hash differs between Python 3.11, 3.12 and 3.14 even with the same PYTHONHASHSEED, so the orders
are taken from the log, not recomputed. Each recording trial draws its own PYTHONHASHSEED (kept in `start`).

The copy runs one call at a time and matches each request by content against the recorded ones (`run.py`, Pool);
it checks each thread's requests went out in its order and each stage after the previous one.
