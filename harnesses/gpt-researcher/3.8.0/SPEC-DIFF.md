# GPT-Researcher 3.8.0: what Fausth would need (collected, not applied)

Against Fausth **0.7.5**. The user's rule: spec changes are collected per harness, not applied; the cross-harness
view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s. Nothing here is decided.

## The question: can Fausth express a fixed pipeline of model stages with program-made searches between them?

**Yes, with 0.7.5's forms, and the bytes match** (static check ALL OK; the recordings token- and wire-identical).
The report is the file's own request; the stages before it are launched runs (§13.1) from `user_prompt` hooks, and
their parsed answers become host values (`AGENT_ROLE_PROMPT` refreshed per request, `SEARCH_RESULTS`, `CONTEXT`);
a line `${if}` block drops the context paragraph when the first search is empty; `deny` gives the abstention text;
`post_response` `retry` is the ten-attempt loop.

What stays runner code: parsing answers as JSON, the searches and the keyword context selection (GPT-Researcher's
own algorithms over the world), the temperatures and the streaming flag.

## G1. `request.temperature` (gap 3)

- **GPT-Researcher:** each stage sets its own temperature (0.15, 0.4, 0.35).
- **Fausth 0.7.5:** `request` holds `max_tokens`, `reasoning_effort`, `tool_choice`, `tools` (§2, §9.5).
- **Stand-in:** `wire.STAGES` adds it per stage.
- **Proposal:** `request.temperature` (a number), rendered by the adapters as their temperature field, absent when
  unset. The same as STORM's T3 (`temperature`, `top_p`, `n` as §9.5 parameters); several earlier entries keep a
  fixed temperature in their wire (Grok Build, Copilot CLI, SWE-agent, Mistral Vibe).

## G2. Fallbacks with a changed request (gap 7): 0.7.5 has the forms but the temperature

- **GPT-Researcher:** after ten failed attempts, a failed report is asked again as one user message (the role
  prompt, a blank line, the report prompt), with ten attempts of its own; the sub-queries are asked again with
  `max_tokens` 8000, then of the SMART model with its limit and temperature 0.35.
- **Fausth 0.7.5:** a `retry` may carry `replace_context` with `system` and `messages` (§5.4) and `request` with
  `sticky` (§9.5). The report's fallback is built that way: `retry` with `replace_context {system: "", messages:
  [{role: user, text: …}]}` (reached in bcp-513, byte-identical; static scenarios `report_fallback`,
  `report_fails`). The sub-queries' first fallback would be a `retry` with `request: {max_tokens: 8000}, sticky:
  true`; the second needs a temperature (G1) and, with different models per role, a model change (the host's).
- **Stand-in:** the sub-query fallbacks aren't built; the replay stops as not covered (not reached).
- **Proposal:** none beyond G1. Small: the spec could say that an empty `system` sends no system message (the
  Chat Completions wire here leaves it out).

## G4. A client-side deadline on each request (gap 12)

- **GPT-Researcher:** `asyncio.timeout(LLM_TIMEOUT)` (300 s) around each wait for the provider; a late answer is a
  failure (`TimeoutError`), counted by create_chat_completion's ten attempts. The request still completes at the
  proxy, which records the whole answer.
- **Fausth 0.7.5:** a request's failure comes from the adapter (§14); timing isn't the harness file's.
- **Stand-in:** the replay reads the failure from the recording (a later request sent before the answer ended).
- **Proposal:** none for the file; a note in §14 that an adapter may fail a request on its own deadline, logged as
  any failure (`attempt` entries), and that recordings show the late answer whole.

## G3. Calls made by the harness, not the model (gap 4)

- **GPT-Researcher:** the searches are its own (the query, each sub-query), in parallel; the model never sees a
  tool. Their results reach later prompts as text.
- **Fausth 0.7.5:** a handler may do anything; its world exchanges are not in the run's log as calls.
- **Stand-in:** the handler searches, the world log holds each exchange, the replay matches them by query.
- **Proposal:** none needed if `docs/gaps.md`'s AgentLab row (A1, a `post_response` decision `call`) lands as a
  general "logged call made by a hook"; otherwise leave it host code with the world log as the record.
- **In 0.7.7** (the user's decision 41): `call` on a `post_response` decision (spec §5.4). queries.yaml declares
  `search` (`offered: false`) and a second `post_response` hook, `searches`, which parses the sub-queries and
  answers `allow` with a call of `search` for each and for the query (the order GPT-Researcher gathers them); the
  child run's log has them as calls of its reply with their results. The first search stays in the `search`
  hook's binding: it comes before any reply, and `call` is a `post_response` decision only. 11 of 11 recordings as
  expected. (build_yaml.py edited alongside; its `--check` needs GPT-Researcher's Python, not rebuilt here: the
  generated text was compared with the script's literals.)

## Small

- **Reading a free-text answer as JSON** (gap 5): json_repair plus fallbacks; host code. Stagehand S2's proposal
  (`reply.output` checked against a format) wouldn't cover it: GPT-Researcher asks for JSON in the prompt, without a
  response format, and repairs what comes.
- **Context selection over the world's pages** (gap 6): PR-Agent P3's row (a host value that is a documented
  function of the world).
