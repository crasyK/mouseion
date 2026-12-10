# R&D-Agent 1.0.0

> **Licence and attribution.** This entry is derived from R&D-Agent (Microsoft) 1.0.0 (MIT; Copyright (c) Microsoft Corporation.). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Specialized round 3 (decision 39): the research-lab entry. R&D-Agent (Microsoft, `rdagent` 1.0.0 of 2026-09-23, MIT)
runs a **data-science R&D loop**: propose (problems, hypotheses, a task sketch), implement (CoSTEER writes and evolves
`main.py` against an evaluator, with a knowledge base and embeddings), run, feed back. Not a tool-calling agent: every
request is a system and a user prompt from R&D-Agent's Jinja templates, every reply text (JSON or a Python block).
Rebuild on Fausth **0.7.6**, 2026-12-10. Research: `research/rd-agent-versions/` (start with `loop.md`). Run:
`runs/2026-12-10-rd-agent-rec1/`.

```
# the static check (R&D-Agent's Python: a 3.11 venv from runs/2026-12-10-rd-agent-rec1/requirements-lock-py311.txt;
# a code venv from kenv-lock-py311.txt; make_tasks.py's tasks; strace on PATH)
.venv/bin/python harnesses/rd-agent/1.0.0/checks/first_check.py <rd python> <tasks dir> <kernel venv> <scratch>
# replay a recording with its world log
.venv/bin/python harnesses/rd-agent/1.0.0/run.py replay <recording.jsonl> --world <world.jsonl> [--tokens F]
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/first_check.py`, 9 lines): two scenarios run through **R&D-Agent's own loop**
  in process (two loops on iris; sockets refused, the model a script: `checks/rd_side.py`, `checks/stub.py`) replay
  token- and wire-identical with every request byte-identical: `main` (21 requests: analysis, problems, hypotheses,
  task, coder, evaluator, embeddings, runner evaluator, feedback, then a second loop on the SOTA) and `trouble` (29: an
  HTTP 500, a non-JSON reply and the JSON hint on the next try, hypotheses failing the target type, a coder reply cut
  at the length limit and continued, failing code and CoSTEER's next step, an evaluator reply without a field and
  build_cls's next attempt). `prompts.yaml` is what `checks/build_yaml.py` makes from R&D-Agent's files; a one-byte
  change in a request, a run's stdout, a scores.csv reading and a reply is each caught.
- **Recorded**: smoke 1 (`iris__27SqxHa`, 27 requests, two loops) **token- and wire-identical**, every request
  byte-identical; smoke 2 (`iris__0Y4HYXP`, the image with every world observer) identical **as far as recorded**
  (10 requests: the homeserver's recording proxy stopped mid-run); the **10 tasks token- and wire-identical**, every
  request byte-identical (digits with R&D-Agent's LLM stdout filter). `tools/verify.py --run rd-agent-rec1`: 12 of 12
  as expected, 270 requests. Spend $0.50 (`runs/2026-12-10-rd-agent-rec1/README.md`).
- `live` is not built: R&D-Agent's world (the code environment, the workspaces) is the launcher itself.

## What R&D-Agent sends

Streamed Chat Completions through LiteLLM 1.102.1 and the OpenAI SDK 2.54.0:
`{"messages":[{"role":"system",…},{"role":"user",…}],"model":M,"reasoning_effort":"high","stream":true,"temperature":0.5}`,
compact JSON; after a cut reply the parts so far follow as assistant messages; after a JSON failure that asked for it
every message ends "\nPlease respond in json format.". Embeddings: `{"model":"openai/text-embedding-3-small",
"input":[…]}`. No tools, no `max_tokens`, no `response_format` on the wire (LiteLLM drops the json_object R&D-Agent
asks for: gap 9). A two-loop trial makes about 20–40 requests.

## How it maps to Fausth

| R&D-Agent | Fausth 0.7.6 | Runner |
|---|---|---|
| one chat call (`build_messages_and_create_chat_completion`) with its 10-try loop | one engine run; its user message is the call's label (never sent) | `LLM.chat` → `Chat(Host)` |
| the templates (`T(uri).r(...)`, Jinja over the prompt YAMLs) | the `prompt` hook's `with` (`prompts.yaml`, `checks/build_yaml.py`) | `rd_text.Templates` (gap 1) |
| `_build_messages`, the JSON hint, continuation parts | `pre_request` hook `prompt` → `replace_context {system, messages}` (user, assistant) | `Chat.call` |
| finish `length` → continue; parse, validate, HTTP failure → a new try; 10 tries → RuntimeError | `post_response` hook `reply` → `retry` / `end` / `allow` | `Chat.call` (gaps 3, 4) |
| temperature, reasoning effort | `request` (§9.5) | `wire.body` |
| the loop: proposal, CoSTEER, runner, feedback, trace, knowledge base | — | `rd_loop.Loop` (gap 2) |
| build_cls (5), wait_retry (11), the coder's same-code retry (5) | a new engine run per attempt | `Loop.build_cls`, `retrying`, `pipeline_implement` (gap 5) |
| embeddings | — | `LLM.embed`, `distance` (gap 6) |
| the code environment, pandas, the clock, the token counter | — | the world log (gaps 7, 8, 10, 11) |

Runner code: `rd_loop.py` about 1,400 lines (the loop), `rd_text.py` 600 (text, parsers, feedback objects), `run.py`
380 (pool, host, replay), `wire.py` 130.

## Gaps: where Fausth and R&D-Agent part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **Jinja templates.** StrictUndefined, includes by URI, loops over objects (experiments, feedback, knowledge), then strip and newline collapsing | the hook's `with` holds the texts; the handler renders (`rd_text.Templates`) | yes |
| 2 | **A program of calls.** Which call comes when and with what: the scheduler, problems → hypotheses → ranking → task, CoSTEER's steps, the runner, feedback, the trace and SOTA, reanalysis after three failures | host (`rd_loop.Loop`) | yes, for the settings used (`Loop.checks` refuses others) |
| 3 | **One retry budget across failure kinds.** HTTP errors, unparseable JSON, a failed type check and 6 continuations used up all count against the same 10 tries; each try starts from fresh messages, the JSON hint stays on once set | host state in the `reply` handler; `retry` / `end` | yes (static: `trouble`) |
| 4 | **A lenient JSON reply check that rewrites the reply.** JSONParser tries the text, a ```json block, Python booleans fixed, both; the caller gets the re-dumped JSON; pydantic's lax types (`"7"` is an int) | the request's `reply_check {lenient: [fence, prose, literals]}` (Fausth 0.7.7): the handler takes `reply.output_text`; a reply cut at the length limit (its parts joined) is still read by `rd_text.json_parse`; the lax types stay in the handler (`validate_target`) | yes (SPEC-DIFF R3) |
| 5 | **Retries above the call that change the prompt.** build_cls appends "Attempt i: … didn't work due to: <error>" to the user prompt (5), wait_retry repeats hypothesis generation (11), the coder appends "Please avoid generating same code" (5) | host: a new engine run each | yes (static: build_cls) |
| 6 | **Embedding requests.** CoSTEER's knowledge base embeds each new graph node, searches by content (threshold 0.999) and ranks solved tasks by similarity; one request per call | host (`LLM.embed`); the world log's similarity matrices are a check and decide numpy's sums | yes |
| 7 | **The code environment.** Every command (`strace … coverage run main.py --debug`, the full run, `runtime_info.py`, `package_info.py`, the submission test) with stdout, exit code, time and files; pandas' reading of `scores.csv` | the world log (`env_run`, `scores`) | yes |
| 8 | **Float sums.** pandas sums the weighted scores left to right (Python 3.12's `sum` compensates and differs); the md5 pick hashes pandas' `to_string` | `plain_sum`; the world log's `rank` is authoritative for `to_string` and checked against the copy's order | yes |
| 9 | **`response_format` asked, not sent.** json_mode calls ask for `{"type": "json_object"}`; LiteLLM drops it for a model its map doesn't know | nothing on the wire, so nothing in the file | — (finding) |
| 10 | **A token count decides a text, and the model trims it.** `filter_redundant_text` asks the model for regex patterns when a stdout's filter prompt is past 10% of `chat_token_limit` tokens (LiteLLM's `token_counter`; head and tail kept past 60%), up to 3 rounds, and applies them | `Loop.filter_redundant_text`; the world log's `tokens`; a byte bound; smoke 1's two counts from an offline supplement (`--tokens`) | yes (digits) |
| 11 | **The wall clock stops evolving.** CoSTEER stops after a step once `develop` has run longer than 4× the debug timeout (2,400 s) | the world log's `evolve_step` | yes |
| 12 | **The submission test file.** `test/submission_format_test.py` is a text from R&D-Agent's prompt YAML injected into the workspace | `prompts.yaml` (a text, not a template) | yes |
| 13 | **The model's regexes.** The filter's patterns run under the `regex` module (120 s timeout); the copy uses `re` | `rd_text.try_regex_sub`; a pattern the two read differently would show as a byte difference | yes (digits) |

Not rebuilt (`NotCovered` when a recording needs it): the runner's debugging step (`DS_RUNNER_MAX_LOOP` > 1), the
planner, the idea pool, critique and rewrite, parallel traces and sibling experiments, merge and draft generators,
component coders (`coder_on_whole_pipeline` false), the test evaluation (`eval/` folders),
knowledge-graph component nodes, R&D-Agent's chat and embedding caches.

## Licences

R&D-Agent: MIT License, Copyright (c) Microsoft Corporation. LiteLLM: MIT. The OpenAI Python SDK: Apache-2.0.
`rd_loop.py`, `rd_text.py`, `wire.py`, `prompts.yaml` are ported from them under their licences.
