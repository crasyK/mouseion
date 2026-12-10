# R&D-Agent 1.0.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.6** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a research loop?

**Each call, yes; the loop, no.** Every chat call is a Fausth run: a `pre_request` hook gives the rendered system and
user prompt (`replace_context`), with R&D-Agent's JSON hint and the parts of a cut reply as assistant messages (0.7.6's
assistant context messages); a `post_response` hook continues, parses, type-checks and retries, and ends the run with
R&D-Agent's RuntimeError after ten tries. Temperature and effort are the file's `request` (0.7.6). That covers every
request byte for byte (static check; the recordings). What stays host code is R&D-Agent itself: the proposal, CoSTEER
with its knowledge base and embeddings, the runner, the feedback and the trace (about 1,400 lines), plus the code
environment's answers from the world log.

## R1. A program of model calls with state across them (gap 2)

- **R&D-Agent:** per loop 5–12 calls in an order decided by the trace (problems by a multiplier over SOTA and failed
  experiments; hypotheses ranked and picked by an md5; CoSTEER's steps until the evaluator accepts; the runner;
  feedback deciding the SOTA). The knowledge base and the trace carry state from call to call and loop to loop.
- **Fausth 0.7.6:** a run is one conversation; detached runs carry no dataflow.
- **Stand-in:** the host runs the loop, one engine run per call.
- **Adds to:** STORM T1, Skyvern K1, AIDE, Open Deep Research. **Proposal:** none for the spec; the recurring answer
  is a host-side pipeline (or a separate pipeline document beside harness files).

## R2. One retry budget across failure kinds (gap 3)

- **R&D-Agent:** HTTP errors, unparseable JSON, a failed type check and a sixth continuation all count against one
  budget of 10 tries; a try starts again from the original messages, but the JSON hint, once set, stays on.
- **Fausth 0.7.6:** `retry` has no count; a failed response reaches `post_response` (0.7.0), and the hook can `end`.
- **Stand-in:** the `reply` handler keeps the count and the flag (host state).
- **Proposal:** small, if it recurs: the `post_response` input could carry the run's retry count (as §9's `attempt`
  entries already count resends), so a file could say "after 10, end" with a `when` condition. Adds to Qwen Code's
  and Claude Code's retry loops.

## R3. A lenient structured-reply check that rewrites the reply (gap 4)

- **R&D-Agent:** JSONParser accepts the text, a ```json block, Python's `True`/`None` fixed, or both, and hands the
  caller the re-dumped JSON; then pydantic's lax `TypeAdapter(target)` (`"7"` passes as an int).
- **Fausth 0.7.6:** `response_format` with a reply check (strict JSON against a schema).
- **Stand-in:** the handler parses and checks; `retry` on failure.
- **Proposal:** none now. If it recurs (AgentLab A1, Skyvern's json_repair, PR-Agent's YAML repair), a named
  `lenient` mode for the reply check, and the checked text as the run's reply. Note the opposite finding too: R&D-Agent
  asks LiteLLM for `{"type":"json_object"}`, but LiteLLM drops it for this model, so the file must not send it
  (gap 9).
- **In 0.7.7** (the user's decision 41): `reply_check {schema?, lenient}` (spec §9.5, §14). The file's `request`
  carries `reply_check: {lenient: [fence, prose, literals]}` (not sent; JSONParser's code block, "Extra data" and
  Python booleans), and `rd_reply` takes `reply.output_text` in a json_mode call; no `output_text` is JSONParser's
  failure (the JSON hint as before). Two things stay host code: the parts of a reply cut at the length limit, joined
  (the engine reads one reply), and pydantic's lax target types (no `schema`: `"7"` passes as an int). The reading
  differs from JSONParser's in edge cases the recordings don't have (a bare ``` block, leading white space before a
  value with trailing text); on the 85 JSON replies of the 12 recordings the engine's value equals JSONParser's
  (checked once with both side by side). The reply text the conversation keeps doesn't matter here (one request per
  call). 12 of 12 recordings as expected.

## R4. Embedding requests inside a harness (gap 6)

- **R&D-Agent:** CoSTEER's knowledge base sends embedding requests to the same endpoint between chat calls; their
  vectors decide which solved task's code a later prompt shows.
- **Fausth 0.7.6:** only chat requests.
- **Stand-in:** the host sends them through the same pool; the world log's similarity matrices check the copy's maths.
- **Proposal:** none; embeddings are retrieval, the host's like any other tool backend. Recorded for the count.

## Covered by 0.7.6 as is

- A cut reply continued as assistant messages (`replace_context` with assistant context messages).
- Temperature in the file (`request.temperature`), effort (`request.reasoning_effort`).
- Retries that end the run with the harness's own error (`post_response` `end`).
