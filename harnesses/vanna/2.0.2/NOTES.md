# Vanna 2.0.2

> **Licence and attribution.** This entry is derived from Vanna 2.0.2 (MIT; Copyright (c) 2024 Vanna.AI). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Vanna.AI's text-to-SQL agent (github.com/vanna-ai/vanna, tag `v2.0.2`, commit `365d0617`, 2026-02-02, MIT): a tool loop
with `run_sql`, `visualize_data` and a tool-usage memory the system prompt tells the model to search first and save
to after. Built as its quickstart notebook builds it, with `OpenAILlmService(base_url=…)` on Chat Completions. Rebuilt
on Fausth **0.7.5**, 2026-12-10. Research: `research/vanna-versions/README.md`. Run: `runs/2026-12-10-vanna-rec1/`
(12 recordings, all TOKEN- and WIRE-IDENTICAL, 92 of 92 requests byte-identical).

```
# replay a recording with the port log beside it (<recording>.world.jsonl)
.venv/bin/python harnesses/vanna/2.0.2/run.py replay recordings/openrouter/<id>.jsonl
# the static check: the ports against the real libraries, five scenarios through the real launcher, three mutations
harnesses/vanna/2.0.2/checks/vanna-python.sh harnesses/vanna/2.0.2/checks/first_check.py
```

## Files

- `harness.yaml`: the system prompt (`${DATE}`), the four tools as Vanna sends them, `argument_text: python_dumps`,
  `check_arguments: none`, the registry's texts, `max_steps: 10`.
- `tools.py`: the bindings, ported from Vanna and its libraries: the argument check (pydantic 2.12.5's lax rules and
  error text), SqliteRunner's dict rows, pandas 3.0.0's `to_csv` and `read_csv` shape, the CSV files and the cut,
  LocalFileSystem's paths, DemoAgentMemory's search; the world log reader.
- `wire.py`: the body, Vanna's stream reader (calls by index, nameless calls dropped, `_raw`/`args` wrapping, the
  `"tool_call"` id), the SDK's retry statuses.
- `run.py`: replay (one Fausth run per question, the host's files and memory shared across a task's questions) and a
  refusing live mode. `checks/`: `first_check.py`, `port_check.py`, `scenarios.py`, `kit_stub.py`.

## Status (2026-12-10)

Recorded and replayed: smoke + 10 BIRD questions + a two-question memory task, all TOKEN- and WIRE-IDENTICAL. Covered
by the recordings: every tool (visualize_data once), sqlite errors back bare (four), the memory found across
questions (similarity 0.96), the 10-round limit (two trials), the 1,000-character cut. Covered only by the static
check (synthetic `check.sqlite` against the KIT stub): argument errors, unknown tools, malformed and non-object
arguments, nameless calls, empty SQL, non-SELECT statements, NULLs and BLOBs in CSV, path escapes, a 500 sent again,
a 400 that ends the question. Ported but not exercised: a stream broken after its headers, a stream `error` chunk, a
third failed try.

## How Vanna maps

| Vanna | Fausth 0.7.5 | Notes |
|---|---|---|
| DefaultSystemPromptBuilder, date per question | `prompt` with `${DATE}`; one run per question | V4 |
| ToolRegistry schemas (pydantic `model_json_schema`) | `tools` as JSON flow | exact |
| pydantic `model_validate` and its error text | `check_arguments: none`; the binding checks | V1 |
| `json.dumps(arguments)` of the parsed dict | `argument_text: python_dumps` | exact |
| stream reader's wrapping (`_raw`, `args`), dropped nameless calls, `"tool_call"` id | the wire | V2 |
| failed result = bare error; `Tool '<name>' not found` | `texts.tool_error: "{error}"`, `texts.unknown_tool` | exact |
| `max_tool_iterations` 10 | `limits.max_steps: 10` | exact |
| no reasoning sent back | `reasoning_replay: none` (wire) | fits |
| DemoAgentMemory, files across questions | host state across runs | V4 |
| Plotly's chart outcome | the world log | V5 (the cut) |
| SDK retries (2, statuses), error → question ends | host (`run.py` Session, HostEnd) | V3 |

Gaps (detail in `SPEC-DIFF.md`):

| # | Gap | Stand-in | Proposal |
|---|---|---|---|
| V1 | Argument check by the tool library (pydantic), its own error text | `check_arguments: none`, the binding ports pydantic | none (custom; Codex/Hermes precedents) |
| V2 | Malformed or non-object arguments wrapped, not refused; nameless calls dropped | the wire | none (adapter) |
| V3 | SDK retries with a cap and an end on other errors | host | none |
| V4 | One process answers several questions, each a fresh conversation, sharing tool state | two Fausth runs of one session (0.7.7: `run_start` logs `session`), the host's state shared | in 0.7.7 (decision 41) |
| V5 | A tool's side outcome (the chart) from a library the model never sees | the world log | none (decision 32) |

## For the user

- **Asked as admin.** The notebook's first user is admin@example.com (group admin, all four tools). A `user` gets three
  tools and a shorter prompt; not recorded.
- **The memory task.** Two toxicology questions in one process so the memory has something to find; the second search
  found the first save (0.96). More memory-heavy designs (many questions per process) are possible; one was enough to
  cover the path.
- **The date.** `${DATE}` is the local date at run start (the PC's, Europe/Berlin); Vanna reads it per question. A
  question asked across midnight would change it mid-task; the copy reads it per question from the world log.
- **Temperature.** AgentConfig's 0.7 never reaches the request (Vanna's adapter drops it); recorded as Vanna sends.
