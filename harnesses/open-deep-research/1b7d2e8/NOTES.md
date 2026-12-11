# Open Deep Research 1b7d2e8

> **Licence and attribution.** This entry is derived from Open Deep Research (LangChain) 1b7d2e8 (MIT; Copyright (c) 2025 LangChain). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

langchain-ai/open_deep_research at `1b7d2e80db9faa586165c60e09096dbbfd483a64` (2025-08-10; no releases; pyproject
0.0.16; MIT), the LangGraph deep-research agent: **a supervisor whose tool runs whole researcher sub-agents in
parallel, each researcher's conversation compressed into one text, then a report.** Static rebuild on Fausth
**0.7.5**, 2026-12-09. Research: `research/open-deep-research-versions/` (start with `graph.md`, then
`concurrency.md`). Run files: `runs/2026-12-10-open-deep-research-rec1/` (not run).

```
# the static check (ODR's Python: checks/odr-python.sh <odr checkout> <dir>; BrowseComp-Plus's: checks/bcp-python.sh)
.venv/bin/python -I harnesses/open-deep-research/1b7d2e8/checks/first_check.py \
    <odr python> <odr checkout> <bcp python> <bcp checkout> <qwen3 tokenizer dir> <scratch dir>
# replay a recording with its world log
.venv/bin/python harnesses/open-deep-research/1b7d2e8/run.py replay <recording.jsonl> --world <mouseion-world.jsonl>
```

## Status (2026-12-09)

- **Static check: ALL OK** (12 lines, `checks/first_check.py`). Four scenarios (`checks/scenarios.py`) run through
  **ODR's own graph** (its frozen lock; sockets blocked except loopback; the OpenAI SDK's requests answered by an
  in-process httpx transport, `checks/odr_side.py`) with **BrowseComp-Plus's own MCP server** on 127.0.0.1 over a
  two-document stand-in corpus (`checks/run_scenario.sh`). The five harness files are what `checks/build_yaml.py`
  makes from ODR's prompts and LangChain's tool conversion, byte for byte. Replays: `main` 23 of 23 requests
  byte-identical (brief; think + 3 researchers in parallel + one over the limit; two searches in one reply with
  non-ASCII arguments and results; an empty search; two 500s re-sent by the SDK; a researcher at the 5-call limit;
  ResearchComplete in both places; the report), `overflow` 9 of 9 (a compression's token-limit 400 and ODR's trim;
  the iteration limit; the report's token-limit 400 and ODR's fixed error report), `brief_retry` 8 of 8 (a brief that
  isn't JSON, re-sent; a search with a wrong argument name: the MCP server's error); `clarify` (clarification on) is
  refused as not covered. A one-byte change in a request, in an MCP answer and in the run's date is each caught.
  Token- and wire-identical (by coverage) in every replay, final report equal to ODR's.
- **Not recorded.** The run files are ready (`runs/2026-12-10-open-deep-research-rec1/README.md`); the image
  hasn't been built; the index and the questions are PC-side downloads.
- `live` exists, its search refuses (Mouseion never runs a live world from its runners); never run.

## What ODR sends

Every request is `POST $OPENAI_BASE_URL/chat/completions` by `AsyncOpenAI` 2.32.0 through langchain-openai 1.1.14,
not streamed, compact JSON with non-ASCII raw, keys `messages, model, max_completion_tokens, [response_format],
stream:false, [tools]`. First a **brief** request: one user message (the question as `Human: …` inside ODR's brief
prompt) with a strict `json_schema` response format `ResearchQuestion` (sent through `chat.completions.parse`, so it
alone has `x-stainless-helper-method`). The brief becomes the user message of the **supervisor** (system prompt with
the date and the two limits; tools `ConductResearch`, `ResearchComplete`, `think_tool`). Each supervisor reply's
`ConductResearch` calls start up to 3 **researchers at once**, each its own conversation (system prompt, the topic
as the user message; tools `ResearchComplete`, `think_tool` and the MCP `search`; search results go back as a list
of text blocks, `[]` for no hit); after 5 replies with calls, a reply without calls, or a `ResearchComplete`, the
researcher's messages are sent once more with the **compression** system prompt and a final user instruction, no
tools, `max_completion_tokens` 8192, and that answer is the `ConductResearch` result. Tool results go back think
first, then research in call order, then the over-limit errors. When the supervisor stops (no calls, ResearchComplete,
or past 3 rounds), one **report** request: a single user message with the brief, the question and every supervisor
tool result. Assistant turns go back with `content: null` and re-serialised arguments (`json.dumps`, non-ASCII raw);
`reasoning_content` is never sent back.

## How it maps to Fausth

| ODR | Fausth 0.7.5 | Runner |
|---|---|---|
| brief (`write_research_brief`) | `harness.yaml`'s `brief` hook (`user_prompt`) launches `brief.yaml` (§13.1) with the brief task; its answer `replace`s the user message with the brief | `odr_brief`, `odr_structured` (post_response `retry` on bad JSON) |
| the supervisor | `harness.yaml`: prompt, three tools, `tool_concurrency: parallel`, `argument_text: python_dumps` | `wire.supervisor_order` (tool-result order) |
| supervisor exits, the report | `exit` hook (`post_response`): the handler checks ODR's three conditions, launches `report.yaml` and answers `end` | `odr_exit`; `FINDINGS` from the supervisor's results |
| `ConductResearch` | `launch: {$include: researcher.yaml}`, `task: research_topic` (Fausth 0.7.8 §13.1): a run per call, its answer the result | `Odr.launch` (the host's launch: the runs one after another; the overflow text by index) |
| a researcher | `researcher.yaml`: prompt, tools incl. MCP `search`; compression hooks: `stop` (no calls), `pre_request` with `when` (5 steps; `ResearchComplete` in the last step) | — |
| compression | the hooks launch `compress.yaml` with `history` (§13.1, 0.7.4) and answer `end` with its text as `result` (0.7.8), the researcher's answer; `post_response` `failed_answer` → `retry` with `replace_context` (token limit) or `end` after 3 | `odr_compress`, `odr_compress_retry` |
| report failure | `report.yaml`'s `failed_answer` hook | `odr_report_failed` (ODR's error texts) |
| prompts' values | host values `${ODR_DATE}`, `${MAX_*}`, `${MCP_PROMPT}`, `${MESSAGES}`, `${RESEARCH_BRIEF}`, `${FINDINGS}` | `Odr.host_values` |
| model, max tokens per stage | `request.max_tokens` per file; the model is the host's | `wire.body` |
| MCP search | a tool declared statically from the server's `tools/list`; results from the world log | `world.py` (langchain-mcp-adapters' conversion) |
| SDK and with_retry re-sends | failures returned to the engine with `attempts` | `Replay.claim` (answered rule per stage) |

Runner code the pattern takes: about 200 lines in `run.py`'s `Odr` class (the stage stack, launches, exits,
findings, the overflow, compression retries) and 70 for threads and claiming in `Replay`; `wire.py` (190) and
`world.py` (110) as for any entry.

## Gaps: where Fausth and ODR part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **A pipeline of model stages** (brief → supervisor → report) where each stage's output becomes the next one's input. Expressed as launched runs from hooks (brief on `user_prompt` with `replace`, report on the supervisor's `post_response` with `end`) | hooks + host handlers | yes |
| 2 | **A tool that runs a sub-agent** (ConductResearch → a researcher harness), several at once. 0.7.5 has launched runs from hooks and `core_spawn` with a handed harness, not a model-facing tool bound to a file's harness | `launch` on the tool (Fausth 0.7.8, decision 45; host binding before) | yes (bytes) |
| 3 | **Tool results ordered by tool, not by call** (think first, then research, then the over-limit errors) | wire stand-in (`supervisor_order`) | yes |
| 4 | **A per-reply limit on one tool's calls** (the first 3 ConductResearch run, the rest get a fixed text) | `max_per_reply` + `texts.over_reply_limit` (Fausth 0.7.6; the runner sets the run's limit) | yes |
| 5 | **A run's result made by a final launched run** (the researcher's answer is its compression, not its last reply). The handler launches `compress.yaml` with `history` and answers `end` with its text as `result`, the run's answer | `end` with `result` (Fausth 0.7.8, decision 45; the host kept the text before) | yes (SPEC-DIFF D1) |
| 6 | **Tool results as content blocks** (MCP `[{"type":"text","text":…}]`, `[]` for none): the engine holds text | host map text → blocks + wire | yes |
| 7 | **Argument text `json.dumps(args, ensure_ascii=False)`** (default separators, non-ASCII raw): 0.7.5's `python_dumps` escapes non-ASCII | `argument_text: {form: python_dumps, ascii: false}` (Fausth 0.7.6) | yes (SPEC-DIFF D2) |
| 8 | **Structured output by response format** (`json_schema`, strict, named) | brief.yaml's `request.response_format`; the handler reads `output` / `invalid_output` (Fausth 0.7.6) | yes (SPEC-DIFF D3) |
| 9 | `max_completion_tokens`, `stream: false`, one model id for every stage (per-stage models would need the host) | wire, host | yes for one model |
| 10 | **Exit rules over the reply** (iterations, no calls, ResearchComplete anywhere: none of the reply's calls runs) | handler (`odr_exit`) | yes |
| 11 | A supervisor call of an unknown tool gets **no** tool message | — | no |
| 12 | **Any error in research ends the research phase** (a researcher's exception, a KeyError) and the report is still written | — (the copy ends `infra_failure`) | no |
| 13 | Researchers left running after that exception (no cancel; their requests continue during the report) | — | no |
| 14 | **The date per request** (`get_today_str()` at each format): the copy uses the world log's start date; a run crossing midnight differs | host value | yes unless midnight |
| 15 | **MCP tools from the server at run time** (two `tools/list` per researcher step): declared statically; the replay checks every listing; a failed listing (no search tool offered) isn't | file + check | yes, failures no |
| 16 | **Three retry layers** (SDK ×3, with_retry ×3, compression ×3) | engine `attempts` + host rules per stage | yes |
| 17 | Headers: `x-stainless-helper-method` on the brief, `x-stainless-retry-count` | not compared (as every entry) | — |
| 18 | **Parallel subgraphs in one recording**: matched by stage, topic and prefix; wire by coverage | `Replay.claim`, `concurrency.md` | yes |
| 19 | `MESSAGES` is `get_buffer_string` of the user's messages (`Human: <q>`) | host value | yes (one message) |
| 20 | `reasoning_content` never sent back | wire (`to_fausth` keeps it in the log only) | yes |
| 21 | `content: null` for an assistant message with calls and no text | wire | yes |
| 22 | Report truncation for models with a known limit (findings cut ×0.9 per retry) | — | no (the kit model has none: the fixed error text is covered) |
| 23 | Invalid tool calls (arguments not a JSON object): the graph sees no calls, the message goes back with them | — | no |
| 24 | Clarification (`allow_clarification: true`): bytes researched (scenario `clarify`), `clarify.yaml` not built; `run.py` refuses such a recording | — | no (off in the run) |

## For the user

Decisions that change what the entry is; the conservative option is what the files do.

1. **Clarification off** (`allow_clarification: false`). A headless run has nobody to answer; ODR's own evaluation
   script turns it off too. On, a "need clarification" answer would end the run with a question. Recommendation:
   off.
2. **Research budgets 3 / 3 / 5** (units, supervisor rounds, researcher tool steps; defaults 5 / 6 / 10). Brief:
   under ~30 minutes per run. Upper bound 60 requests plus retries; the defaults allow ~5× that. Recommendation:
   these for run 1; one default-budget run later if the copy holds.
3. **The world: BrowseComp-Plus's own MCP server**, BM25 over its prebuilt index, search only (its default; no
   `get_document`, which is off unless `--get-document`). DR Tulu 2's corpus server isn't MCP: ODR would need our
   shim between them. Recommendation: BrowseComp-Plus's server as shipped (`research/.../world.md`).
4. **The questions:** decrypted on the PC at run time with BrowseComp-Plus's own code, never committed; only ids and
   sha256 hashes written down. The recordings and world logs contain them: keep them out of anything published.
   Recommendation: as built; say if recordings may leave the homeserver.
5. **Downloads on the PC:** the BM25 index (2.17 GB) and the encrypted dataset (about 2.8 GB, needed to decrypt 10
   questions) at pinned Hugging Face revisions, plus a ~4 GB image (torch CPU and Java for Pyserini).
   Recommendation: as built; the dataset cache can be deleted after `prepare-tasks.py`.
6. **One image, two Pythons:** ODR in 3.11.15 (its lock), BrowseComp-Plus in 3.10 (its lock). The Python patch
   level is in every request's `x-stainless-runtime-version` header (not compared).
7. **Risk: KIT and `response_format: json_schema`.** The brief is ODR's first request; if KIT refuses a strict JSON
   schema (or answers with text around the JSON), ODR dies after three tries and no run gets further. The smoke run
   shows it; the README says to stop there. A fix would change ODR's settings (there is none for the method) or
   code: the user's decision if it happens.
8. **No Harbor** (the brief): one container per question, the MCP server inside it on loopback.

## Licence

Open Deep Research is MIT-licensed; the harness files' texts and the ports in `run.py`, `wire.py` and `world.py`
copy its code and text (and langchain-openai's and langchain-mcp-adapters' behaviour, both MIT):

```
MIT License

Copyright (c) 2025 LangChain

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
