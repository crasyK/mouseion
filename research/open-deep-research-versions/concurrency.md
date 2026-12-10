# Parallel researchers on the wire, and how a recording is matched

ODR runs up to `max_concurrent_research_units` researcher subgraphs at once (`asyncio.gather` in `supervisor_tools`),
and each researcher runs its own tool calls at once too. The recording proxy sees their requests interleaved, in
arrival order, under one trial id. Nothing in a request names the subgraph: no header (the OpenAI SDK's headers are
the same for every request; `x-stainless-retry-count` only counts the SDK's own retries), no `user` or metadata
field, the same model and path.

## What does identify a request

ODR's requests carry their origin in their own text:

| Stage | How a request shows it |
|---|---|
| brief | `response_format.json_schema.name == "ResearchQuestion"` (clarify: `ClarifyWithUser`) |
| supervisor | system prompt starts `You are a research supervisor.` |
| researcher | system prompt starts `You are a research assistant conducting research`; **the first user message is the research topic** (the supervisor's `ConductResearch` argument, verbatim) |
| compression | system prompt starts `You are a research assistant that has conducted research`; the first user message is the same topic |
| report | a single user message starting `Based on all the research conducted` |

A stage's later requests extend its earlier ones (each researcher's conversation only grows), so within a stage and
topic a recording is split into **threads by the prefix relation**: a request joins the thread whose last request
is a prefix of it (or equal to it: a re-send). Compression requests are the exception: a token-limit retry sends a
*shorter* list (trimmed), so a compression thread accepts a request that is a prefix of the previous one. Two
researchers given the same topic make two threads (their first requests are equal; the next ones differ).

## The replay

`run.py` runs the copy's researchers **one after another**. A researcher's first request claims the thread on its
topic whose first request equals it (else the first unclaimed one on that topic, so a difference is reported), and
walks that thread in order. Because every request of a thread depends only on that researcher's own history and the
world's answers, the order in which the copy runs the researchers changes no request. The supervisor, the brief and
the report have one thread each.

The two verdicts:

- **token-identical:** every request the copy builds equals the recorded one (JSON-normalised), and the report says
  how many are the same bytes;
- **wire-identical by coverage:** every recorded request is sent by the copy exactly once, with the same method,
  path and body. The *order* across threads isn't compared (it's the network's and asyncio's, not the harness's);
  within a thread it is.

## The world under concurrency

The MCP server's exchanges (the world log) interleave the same way. The copy takes a search's answer by tool name
and canonical arguments, the first unused one in the log's order: two researchers that search the same query at
different times get the same index's answer either way (BM25 over a fixed index is deterministic), so the choice
can't change a request.

## What this doesn't cover

- After a researcher's exception the others keep running while the report is written (no cancel); their late
  requests would be recorded after the report. Not built (gap 13).
- A researcher that dies mid-thread (its request is never answered) ends the copy where the recording does.
