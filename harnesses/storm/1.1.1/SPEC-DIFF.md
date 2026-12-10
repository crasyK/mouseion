# STORM 1.1.1: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a dspy pipeline?

**One call, yes; the pipeline, no.** Each dspy predictor call is a Fausth run: a `pre_request` hook renders the
prompt (`replace_context`, one user message), a `post_response` hook extracts the fields and, for a missing one,
answers `retry` with dspy's shorter `max_tokens`; the hook renders the extension prompt on the next request. That
covers every request byte for byte (static check; the recordings). What stays host code is STORM itself: which
predictor runs when, with which inputs made from which earlier outputs, in which threads, plus retrieval and the
article's data structures (about 450 lines of `storm_text.py` and 300 of `run.py`'s pipeline). A Fausth file
describes one request's making, not a program of 30 to 60 requests.

## T1. A program of model calls (gap 2)

- **STORM:** persona → N concurrent conversations (writer question → queries → retrieval → expert answer, up to
  `max_conv_turn` turns) → outline twice → M concurrent sections → lead. Each step's inputs are earlier outputs after
  STORM's own text processing.
- **Fausth 0.7.5:** a run is one conversation with one model; `core_spawn` children are model-chosen; detached runs
  (0.7.3) are host-started but carry no dataflow.
- **Stand-in:** the host runs the pipeline and calls the engine once per predictor (as PR-Agent per command, ODR per
  stage).
- **Proposal:** none for the spec now. If several entries want it (ODR, GPT-Researcher, STORM, AIDE), a separate
  "pipeline" document listing named calls (`harness`, inputs as `${}` over earlier outputs, `parallel: true`) could
  sit beside harness files; the engine stays per run. Recommendation: keep it host-side and log the call graph.

## T2. A typed prompt template with fields (gap 1)

- **STORM:** dspy 2.4.9's TemplateV2: instructions, "Follow the following format." with each field's prefix and
  description, the query with layout rules (augmented `\n\n` past three fields or multi-line values; `" ".join(split())`
  for fields without `format=str`), the last field as a bare prefix; extraction splits the reply at the next
  field's prefix.
- **Fausth 0.7.5:** `${NAME}` and line `${if}` blocks; nothing parses a reply into fields.
- **Stand-in:** signatures.yaml (the template data, made by dspy's own `signature_to_template`) in the hook's `with`;
  the handler renders and extracts (`dsp_template.py`, 134 lines).
- **Proposal:** none in the spec (P1's "a handler may render `with` texts in any engine" covers it); the
  field-extraction half is Stagehand S2's "read a structured reply" in another shape.

## T3. Sampling changed by a retry (gap 3)

- **STORM:** dspy's extension request sends `n: 1` and `temperature: 0.0` besides the halved `max_tokens`; each
  predictor's `max_tokens` is its LM role's (five roles).
- **Fausth 0.7.5:** a `retry` may carry `request: {max_tokens, reasoning_effort, tool_choice, tools}` (§9.5);
  sampling is the host's, so the host must know that the next request is an extension (here it does: its own handler
  answered the retry).
- **Stand-in:** the `parse` handler sets a host flag; `wire.body` writes `n` and `temperature`.
- **Proposal:** `temperature` (and `n`, `top_p`) as §9.5 request parameters, so a `retry`'s change is in the file and
  the log. Recurs: Qwen Code's and Claude Code's retries change only `max_tokens`; AIDE and Vanna send fixed
  temperatures from the host. Small.

## T4. A reply served from the harness's cache (gap 5)

- **STORM:** an lru_cache and LiteLLM's disk cache answer a request identical to an earlier one without sending it
  (6 to 10 of 32 calls in the static check's `same-personas`, as the threads race).
- **Fausth 0.7.5:** a response is logged after a request; nothing marks one that never reached a model.
- **Stand-in:** the host answers from its cache; the log shows an ordinary response.
- **Proposal:** a response extra `cached: true` (with the step of the response it repeats), so a replay knows no
  request went out. Small.

## T5. Concurrent runs whose order is the world's (gap 6)

- **STORM:** threads for conversations and sections, `as_completed` order into the next stage; `list(set(...))`
  orders by Python's per-process string hash.
- **Fausth 0.7.5:** detached runs (§13.2) are ordered by the host; the engine has no notion of a thread pool.
- **Stand-in:** the world log records each order; the replay matches requests by content.
- **Proposal:** none; it is the host's and the world's, as for Open Deep Research (its D-row on concurrency).

Fits as is: `replace_context` with one user message per call, `post_response` `retry` with `request: {max_tokens}`
and the next `pre_request` re-rendering, `end` for dspy's raise on a null reply, `request: {tools: []}`,
`attempt` entries for the SDK's resends.
