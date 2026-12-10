# DeerFlow 2.2.0 in Fausth 0.7.6

> **Licence and attribution.** This entry is derived from DeerFlow (ByteDance) 2.2.0 (MIT; Copyright (c) 2025 Bytedance Ltd. and/or its affiliates; Copyright (c) 2025-2026 DeerFlow Authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

DeerFlow 2.0 (ByteDance, github.com/bytedance/deer-flow, tag `v2.2.0` = `58fc5bd5b8e6`, 2026-11-04, MIT), its lead
agent as the README's embedded Python client runs it (`DeerFlowClient.stream`), with `config.example.yaml` as
shipped apart from the model and the search endpoint. Specialized round 3 (decision 39). Research and the sources'
line references: `research/deerflow-versions/README.md`. Recordings and verdicts:
`runs/2026-12-10-deerflow-rec1/README.md`.

## Files

| File | What |
|---|---|
| `harness.yaml` | the lead agent: system prompt (its date as `${DF_DATE}`), the 15 tools DeerFlow offers, request settings, hooks |
| `summary.yaml` | the summarization request (LangChain's `DEFAULT_SUMMARY_PROMPT`, one user message, no tools), launched by `df_context` |
| `checks/build_yaml.py` | writes both from `research/deerflow-versions/` (`--check`: byte-equal) |
| `deerflow.py` | the port: tool-output budget (externalized files and their preview), sanitization of web results, artifact registry and handles, the durable-context message, the summarization trigger, cutoff and chunking, SearXNG rows |
| `tool_output_synopsis.py` | DeerFlow's file, vendored unchanged (MIT header) |
| `wire.py` | the Chat Completions body as langchain-deepseek/langchain-openai build it, and the SSE reader |
| `run.py` | the bare runner: `replay <recording> --world <world log>` |
| `checks/first_check.py` | the static check: DeerFlow's own code offline against the copy (`checks/README.md`) |

## How it maps

- **The loop** is Fausth's: one request, calls run, results back, until a reply without calls.
- **`df_frame`** (`user_prompt`, replace): InputSanitizationMiddleware's framing of the question.
- **`df_tool_output`** (`post_tool`, replace, `wrap: false`): sanitization of `web_search`/`web_fetch` results
  (blocked tags, boundary tokens), then ToolOutputBudgetMiddleware: a result over 12000 characters is written to
  `/mnt/user-data/outputs/.tool-results/<tool>-<sha256>.txt` and the model sees DeerFlow's preview (head 2000,
  tail 1000, the vendored synopsis). `read_file` is exempt and reads those files back.
- **`df_context`** (`pre_request`): keeps the runner's mirror of DeerFlow's state; runs DeerFlowSummarization
  (trigger at 32000 counted tokens, keep 10 messages, trim 15564) through a `harness_binding` that launches
  `summary.yaml`; captures skill reads (DurableContextMiddleware's `skill_context`: a successful `read_file` of a
  `SKILL.md` under `/mnt/skills`, deduplicated by path, the last 8); answers `replace_context` with the durable-context
  message (`<durable_context_data>`: the summary, the active skills, then the artifact registry) as a transient
  user message before the question, the kept messages by index, and the
  system prompt with the authority contract appended once a summary or an artifact exists.
- **`df_recursion`** (`post_response`, end at model call 7): LangGraph's recursion limit of 100 super-steps
  (config.example.yaml's `recursion_limit`) is reached in the 7th model call's step; its calls never run.
- **Wire** (`wire.py`): body keys in langchain-openai's order, `name: "user-input"` on the question, `reasoning_content`
  on assistant turns ("" beside calls when there was none), `tool_stream` and `thinking` from the GLM profile.
- **Arguments**: `argument_text: {form: python_dumps, ascii: false}`.
- **World** (`run.py`): `web_search` pages the SearXNG stand-in as SearxngClient does (`format=json&language=auto&pageno=N`,
  until 5 results or an empty page) and answers its JSON rows; `web_fetch` answers Jina's connect error with the
  sandbox's name-lookup text (`dns_probe` in the world log's start line); `read_file` reads the budget's files and
  the skill files DeerFlow ships that a recording read (`research/deerflow-versions/skills/`, DeerFlow's text).
  Message ids, tool message ids and the thread id (the artifact handles' seeds) come from the world log's `state`
  lines.

## Gaps (spec items in `SPEC-DIFF.md`)

1. DeerFlow counts tokens its own way for the summary trigger (LangChain's `count_tokens_approximately`, scaled by the
   last reply's reported total); Fausth's `tokens` condition counts its own way. Runner code.
2. Artifact handles hash the thread id and the framework's message ids (uuid4): host values from the world log.
3. The recursion limit counts graph super-steps, not model calls; the file counts the calls it amounts to (7) for
   this middleware stack.
4. `name` on the user's message, `tool_stream` and `thinking` in the body: the wire.
5. Not covered (the replay stops as not covered if reached): line ranges of `read_file`, a skill file the copy
   doesn't keep (only `deep-research/SKILL.md` so far), any tool other than
   `web_search`, `web_fetch`, `read_file`; a budget fallback (no output directory); `read_file` over its 50000-character
   limit; argument validation errors; summaries reported by the provider (`deepseek`'s usage path, never reached with
   OpenRouter); clarification, subagents and plan mode (off), memory updates (queued after the run, never sent).

## For the user

The files take DeerFlow's shipped settings; alternatives, all yours to decide:

1. **Recursion limit 100 (config.example.yaml): kept, decision 40.** 8 of the 10 recorded questions hit it after 7
   model calls and ended with `GraphRecursionError` and no answer (bcp-876 and bcp-1089 answered). DeerFlow's web UI
   sends 1000 (`frontend/src/core/threads/hooks.ts`), about 70 calls.
2. **Subagents and plan mode ("Ultra") off** (the client's defaults); the memory update is never sent: only the lead agent runs.
3. **`web_fetch` fails in the sandbox** (no egress but the proxy): Jina's connect error goes back to
   the model, as it would offline. The BrowseComp-Plus documents are reachable only through `web_search`. `image_search` was never called (not covered).
4. **Search titles and URLs are the stand-in's**: BrowseComp-Plus returns doc ids and text; the SearXNG stand-in
   gives each a synthetic `https://browsecomp-plus.invalid/doc/<docid>` URL and the snippet's first line as title (`runs/2026-12-10-deerflow-rec1/bcp_searxng_server.py`).
5. **Spending guard**: the launcher stops a trial at 40 answered model requests or 30 minutes (never reached: at most
   9 per run).
6. **GLM's reasoning**: with `max_tokens` 131072 no reply ended on its limit.
