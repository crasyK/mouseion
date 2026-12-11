# Open Deep Research 1b7d2e8: what Fausth would need (collected, not applied)

Against Fausth **0.7.5** (`docs/spec-v0.7.md`). The user's rule: spec changes are collected per harness, not applied;
the cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a supervisor that delegates to parallel sub-agents?

**Yes, with what 0.7.5 has, and the bytes match** (static check ALL OK: 40 of 40 requests byte-identical over three
scenarios run through ODR's own graph). The forms used:

- the **pipeline** (brief → supervisor → report) as launched runs (§13.1) from hooks: `user_prompt` launches the
  brief and answers `replace` with its text; the supervisor's `post_response` hook checks ODR's exit rules, launches
  the report and answers `end`;
- the **sub-agent tool** (`ConductResearch`) as a host binding that runs `researcher.yaml`, with
  `tool_concurrency: parallel`;
- the **compression** as a launched run with `history` (0.7.4) from the researcher's `stop` hook and two
  `pre_request` hooks with `when` counts (`steps`, `since: ResearchComplete`), and its token-limit trim as a
  `post_response` `retry` with `replace_context`;
- per-stage prompts and `max_tokens` per file; values as host values filled when a hook fires (§2.1).

**What stays runner code:** the stage stack and the glue between files (about 200 lines): which binding runs which
file, the per-reply limit on `ConductResearch`, the exit check, `FINDINGS`, keeping the compression's text as the
tool's result. And three wire stand-ins (result order, content blocks, the response format).

**The smallest spec forms** that would move the most into the file: D1 (a run's result from its `end`), D4 (a tool
bound to a file's harness) and D3 (a response format); D2 and D5 are small adapter-level additions.

## D1. `end` with a result (gap 5)

**In Fausth 0.7.8** (decision 45): `end` takes `result`, the run's answer; the compression handler answers
`{decision: end, result: <its text>}` on `stop` and `pre_request`, and the host no longer keeps the text.

- **ODR:** a researcher's answer to the supervisor is its compression (a final launched run on its history), not
  its last reply.
- **Fausth 0.7.5:** a launched run's answer is its final text, the last top-level assistant entry (§13.1, §10);
  `end`'s `text` is logged, not shown (§5.4).
- **Stand-in:** the compression handler stores the launched run's text in the host; the `ConductResearch` binding
  returns it.
- **Proposal:** `end` takes an optional `result` (a string) that becomes the run's final text (what `core_spawn`
  and a launching binding return), logged with the end. A handler that launched a compression answers
  `{decision: end, result: <its text>}`.
- **Recurs:** likely any harness whose sub-agent reports through a summarising step; to check against the
  sub-agent rows in `docs/gaps.md`.

## D2. `argument_text: json_dumps` (gap 7)

- **ODR:** langchain-openai re-serialises a call's arguments with `json.dumps(args, ensure_ascii=False)`: default
  separators `", "` and `": "`, non-ASCII written raw.
- **Fausth 0.7.5:** `model_order`, `sorted_ascii`, `as_sent`, `python_dumps` (non-ASCII escaped).
- **Stand-in:** `python_dumps` in the files, `wire.arguments` re-writes with `ensure_ascii=False`. With ASCII-only
  arguments both are the same bytes.
- **Proposal:** a fifth form, `python_dumps_unicode` (Python's `json.dumps(…, ensure_ascii=False)`): or a modifier,
  `argument_text: {form: python_dumps, ascii: false}`. LangChain (Python) is the common source.
- **Recurs:** every LangChain/LangGraph-based harness on OpenAI-compatible endpoints.

## D3. `request.response_format` (gap 8)

- **ODR:** the brief (and clarify) ask for structured output: `response_format: {type: json_schema, json_schema:
  {schema: {…, additionalProperties: false}, name: ResearchQuestion, strict: true}}`, no tools.
- **Fausth 0.7.5:** no response format (§9.5 request parameters don't include one).
- **Stand-in:** `wire.py` adds it for the brief's stage; the file's `post_response` hook checks the JSON.
- **Proposal:** `request.response_format: {name: <id>, schema: <JSON Schema>, strict: true|false}`, rendered by the
  Chat Completions adapter as above (the adapter adds `additionalProperties: false` only when the schema has it:
  the file writes the schema as sent), by Responses as `text.format`, by Anthropic as a forced tool (or omitted where
  unsupported, the adapter's note). The model's text answer is the JSON; the check stays a hook.
- **Recurs:** likely other LangChain `with_structured_output` users; AIDE's forced review function (its A1) is
  the tool-shaped cousin.

## D4. A model-facing tool bound to a file's harness (gap 2)

**In Fausth 0.7.8** (decision 45): `ConductResearch` carries `launch: {$include: researcher.yaml}` and
`task: research_topic`; the host's `launch` runs the researcher it is handed, and the run's answer (D1) is the result.

- **ODR:** `ConductResearch(research_topic)` runs a researcher with that topic as its task; several in one reply
  run at once.
- **Fausth 0.7.5:** launched runs are hook handlers (§13.1) or `core_spawn` with a harness the model hands over
  (§10); a declared tool bound to a harness named in the file isn't a form.
- **Stand-in:** the host binding calls the engine on `researcher.yaml`.
- **Proposal:** the existing open row in `docs/gaps.md` ("A model-facing tool bound to a sub-agent the file
  names"); ODR adds two requirements to it: the calls of one reply run in parallel (`tool_concurrency: parallel`
  already says so), and the answer can come from D1.

## D5. A per-reply limit on a tool's calls (gap 4)

- **ODR:** the first `max_concurrent_research_units` `ConductResearch` calls of a reply run; each later one is
  answered `Error: Did not run this research as you have already exceeded the maximum number of concurrent research
  units. Please try again with {N} or fewer research units.`
- **Fausth 0.7.5:** `limits.max_tool_calls` counts the run; `pre_check` sees one call, not its index in the reply.
- **Stand-in:** the binding counts the reply's calls.
- **Proposal:** a tool's `max_per_reply: N` with a `texts.over_reply_limit` (`{max}`), the later calls answered
  without running. Small; also the shape of "at most one call per turn" rules elsewhere.

## Not proposed

- **Tool results ordered by tool** (gap 3: think first, then research, then over-limit errors). It is ODR's code
  structure, not a policy any other harness shares so far; the wire reorders. If a second harness needs it:
  `tool_result_order: [<tool ids>]`.
- **Content blocks as tool results** (gap 6): a binding returning parts. Waits for a second harness that sends
  block lists.
- **Errors that end a phase** (gaps 11–13): ODR's `except … or True`; not a form worth a spec item.
- **Retry layers** (gap 16): sampling and retries are the host's (§9.5).
