# DB-GPT 0.8.3

> **Licence and attribution.** This entry is derived from DB-GPT 0.8.3 (MIT; Copyright (c) 2023 magic.chen). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

DB-GPT's agentic data assistant (github.com/eosphoros-ai/DB-GPT, tag `v0.8.3`, commit `547882b8`, 2026-11-17, MIT):
`POST /api/v1/chat/react-agent` with a SQLite datasource selected, a `ToolCallingReActAgent` with native function
calling, 33 tools (SQL, Python, files, skills, sub-agents, reports, dashboards) and a memory of five fragments that
every request is rendered from. Rebuilt on Fausth **0.7.6**, 2026-12-10. Research: `research/dbgpt-versions/README.md`.
Run: `runs/2026-12-10-dbgpt-rec1/` (12 recordings, all TOKEN- and WIRE-IDENTICAL, 44 of 44 chat requests and 54 of
54 embedding requests byte-identical).

```
# replay a recording with the port log beside it (<recording>.world.jsonl)
.venv/bin/python harnesses/dbgpt/0.8.3/run.py replay recordings/openrouter/<id>.jsonl
# the static check: the harness file rebuilt from the first request, the smoke replayed, three mutations caught
.venv/bin/python harnesses/dbgpt/0.8.3/checks/first_check.py
# the ports against DB-GPT's own code (in DB-GPT's venv, sockets blocked)
netjail3 <log> lo <DB-GPT venv>/bin/python -I harnesses/dbgpt/0.8.3/checks/port_check.py
```

## Files

- `harness.yaml`: the system prompt (`${DATABASE}`, the database block DB-GPT renders with jinja2), the 33 tools as
  DB-GPT sends them, `check_arguments: none`, a `pre_request` hook `step` (`replace_context` with the rendered
  messages; the memory's texts, the five-fragment window, the snapshot directory, the context budget in `with`) and a
  `post_response` hook `reply` (the round's action and check; the failure texts and `max_retry_count` 60 in `with`).
  `prompt` and `tools` come from `checks/build_yaml.py` (head and tail templates beside it).
- `tools.py`: the bindings, ported from DB-GPT: `run_tool` and its failure markers, `sql_query` (read-only check,
  the markdown table, the 50-row note, the 20,000-character cut, the artifact id from the uuid log), terminate's
  placeholder check, `run_tools_batch`'s joins, `verify`, the memory fragments and their rendering, the text ReAct
  parser (`parse_current_step`) and its action path, the datasource summaries' texts and chunk groups; the world log.
- `wire.py`: the body (key order, `max_tokens` 16384, `temperature` 0.6, `tool_choice: auto`), the stream reader,
  the null-stream and SDK retries.
- `run.py`: replay (one Fausth run per question, the dialogue's earlier turns from the world's final answers; the
  embedding requests matched by content) and a refusing live mode. `checks/`: `first_check.py`, `port_check.py`,
  `build_yaml.py`, `kit_stub.py`.

## Status (2026-12-10)

Recorded and replayed: smoke + 10 BIRD questions + a two-question memory task, all TOKEN- and WIRE-IDENTICAL.
Covered by the recordings: native calls (single and parallel: 2 of the 44 replies call several tools), the text
ReAct path (11 replies without native calls: terminate as text, `sql_query` with a JSON object
input, an action with no input, a made-up action `sql_query (3 parallel calls)`), terminate's placeholder refusal,
`no_step`, a tool raising (`sql_query` without `sql`), the earlier turn in the memory task, the 50-row note, the
side embeddings (one database's columns over 512 characters split into field chunks). Covered only by the port
check: the parser on 24 texts, the column split on 2,000 tables. Not reached: the context manager past its normal
state, a result over 100,000 characters (persisted), the round limit, sub-agents, the report agent, Python, the
900 s timeout, null streams and SDK retries.

## How DB-GPT maps

| DB-GPT | Fausth 0.7.7 | Notes |
|---|---|---|
| system prompt, jinja2 with the database block | `prompt` with `${DATABASE}` | D8 |
| ToolPack schemas | `tools` as JSON flow | exact |
| every request rendered from memory (history, fragments, question) | `pre_request` `replace_context` messages | D1 |
| `act`: the ToolPack runs the calls, `run_tools_batch` joins them | `post_response` `retry` with `call` (0.7.7): the engine runs them through the tools' bindings, not rendered; the next `pre_request` joins them | D2 |
| `verify` and its failure texts, `max_retry_count` 60 | `post_response` `retry` / `end`; texts in `with` | D2 |
| ShortTermMemory(5), the snapshot path in the observation | host memory; texts and window in `with` | D3 |
| text ReAct fallback (`parse_current_step`, terminate's override) | the `post_response` handler parses it; the step is its `call` (0.7.7) | D4 |
| ContextManager layers 1–4, results over 100 k persisted | not rebuilt; the replay checks the normal state | D5 |
| null stream resent (3 tries), SDK retries (2) | host (wire, Session) | D6 |
| datasource summaries' embeddings | host side requests, matched by content | D7 |
| earlier turns as user/assistant pairs | one Fausth run per question in one session: `session.history` (0.7.7), kept by index | D9 |
| 900 s per question, sub-agents, report agent | not rebuilt | D10 |
| reasoning never sent back | `reasoning_replay: none` (wire) | fits |

Gaps (detail in `SPEC-DIFF.md`):

| # | Gap | Stand-in | Proposal |
|---|---|---|---|
| D1 | Each request rendered afresh from the agent's memory; the model's calls shown back only as "Thought/Action/Action Input" text | `pre_request` `replace_context` with every message, each request | none needed (0.7.5 continues the chain; it fits); a note that an agent with no conversation fits this form |
| D2 | The host runs the calls after the reply and decides retry or end | `post_response` `retry` with `call`; the round finished at the next `pre_request` | in 0.7.7 (decision 41) |
| D3 | A memory window of five fragments with a snapshot path per step | host memory; texts in `with` | none (host state) |
| D4 | A text ReAct fallback when the reply has no native call | the `post_response` handler parses it, the engine runs it as `call` | in 0.7.7 (decision 41) |
| D5 | Context management in four layers by token share (truncate, drop rounds, summary request, reactive) | not rebuilt; replay requires the normal state | 0.7.4 `when` `tokens` + `replace_context` cover layers 1–3 in principle; not exercised |
| D6 | A null stream resent up to three times; SDK retries | host | none |
| D7 | Embedding requests of the datasources' schema at start-up and registration | host, side requests | none (side calls, as Hermes's and Open Deep Research's) |
| D8 | The database block rendered by jinja2 from the connector | `${DATABASE}` host value | none |
| D9 | Earlier turns of a conversation as question/final pairs before the memory | `session.history` and `{keep: i}` in `replace_context` | in 0.7.7 (decision 41) |
| D10 | A wall-clock limit per question (900 s); sub-agents and the report agent | not rebuilt | not exercised |

## For the user

- **The path.** The web UI's data assistant (`chat_react_agent`) is the 0.8 line's agent; DB-GPT's older
  `chat_with_db_execute` (one prompt, one SQL) would be a different, simpler entry. Recommendation: keep the agent;
  record the old mode only if the SQL comparison wants a one-shot baseline.
- **Built-in examples.** DB-GPT summarises its two example databases (Olist, Walmart) at every start; they are in
  every recording's embedding requests. Kept as shipped (the conservative choice).
- **Embeddings.** OpenRouter serves `openai/text-embedding-3-small`, so the summaries' embeddings went through the
  proxy (54 requests, raw in the recordings); no local model.
- **Context management** stays in its normal state on BIRD (the largest request is 17,663 prompt tokens, 15 % of the
  115,904-token budget; the warning state starts at 70 %); recording a long task to exercise layers 1–3 is possible and is a separate run.
- **The first smoke** (`smoke__fnxdbbH`) predates the launcher's `get_columns` log and is superseded by
  `smoke__pVKro6z`; **`student_club-simple__WI881U2`** predates the log of synchronous tools (`read_file`) and is
  superseded by `student_club-simple__b9qELpq`. Both stay in `recordings/openrouter/`, outside the manifest.

DB-GPT is MIT licensed: Copyright (c) 2023 magic.chen. The prompt and tool texts in `harness.yaml` are DB-GPT's.
