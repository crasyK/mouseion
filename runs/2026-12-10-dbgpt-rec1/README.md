# DB-GPT 0.8.3, recording run 1 (2026-12-10)

Specialized round 3 (decision 39; brief `docs/briefs/specialized-round2-entry.md`). DB-GPT's agentic data assistant
(the web UI's `chat_react_agent`, `ToolCallingReActAgent` with native function calling), on the gaming PC, answered
a smoke and Vanna's 12 BIRD dev questions (11 trials) through the OpenRouter recording proxy; the rebuild
(`harnesses/dbgpt/0.8.3/`) replays all 12 recordings TOKEN- and WIRE-IDENTICAL, 98 of 98 requests byte-identical
(44 chat, 54 embedding).

## Setup

| | |
|---|---|
| DB-GPT | GitHub tag `v0.8.3`, commit `547882b8`, archive sha256 `98dc6cda…17c4` (PyPI has only 0.8.2) |
| Install | `Dockerfile`: `python:3.11-slim@sha256:70328419…`, uv 0.11.29, `uv sync --frozen --all-packages --no-dev` with the extras of DB-GPT's openai profile (base, proxy_openai, rag, storage_chromadb, dbgpts), tiktoken's `cl100k_base` file checked by sha256; the world at `/tasks` (sha256s checked at build); runs as an unprivileged user. Image `sha256:ee1f4176e52a…` (rebuilt for job rec1b, see The run) |
| Launcher | `mouseion_dbgpt.py`: DB-GPT's webserver with its `openai` profile config, the task's database registered as a datasource, each question sent as the web UI sends it (`chat_mode: chat_react_agent`, `temperature: 0.6`, `max_new_tokens: 8000`, locale en); the `question` tool's wait answered with a refusal. Observers log the connector's reads (`db`), the tools' raw results (`tool`, async and sync), uuid draws, the context state and each SSE final answer to `mouseion-world.jsonl` (`research/dbgpt-versions/world.md`) |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789`; embeddings `openai/text-embedding-3-small` the same way. DB-GPT sends `max_tokens` 16384, `temperature` 0.6, no reasoning effort |
| Sandbox | `sandbox.sh`: internal Docker network `mouseion-dbgpt-sbx` (no route out), a placeholder key; the key forwarder `keyfwd.py` the only neighbour; `check-sandbox.sh` passed before every job; `key_in_out` 0 in every trial; 2 CPUs and 4 GB per container. The model's SQL runs in the trial's container on its database copy |
| Tasks | `tasks.json`: Vanna's (`runs/2026-12-10-vanna-rec1/`, BIRD dev, CC BY-SA 4.0): smoke + one `simple` and one `moderate` question on each of five databases + `memory` (two toxicology questions in one conversation) |

## The run

```
# on the homeserver: copy this folder and Vanna's world to the PC (~/mouseion/dbgpt, world/ beside the files)
# on recording-pc
docker build -t mouseion/dbgpt:0.8.3-rec1 .
ONLY=smoke JOB=dbgpt-0.8.3-smoke2 ./record-dbgpt.sh      # the smoke
./record-dbgpt.sh                                        # the 11 tasks, 4 at a time
ONLY=student_club-simple JOB=dbgpt-0.8.3-rec1b ./record-dbgpt.sh
# on the homeserver: the port log next to each recording, then replay
scp recording-pc:mouseion/dbgpt/jobs/<job>/<trial>/mouseion-world.jsonl recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run 2026-12-10-dbgpt-rec1
```

- The static check first (`harnesses/dbgpt/0.8.3/checks/first_check.py`, all OK; `port_check.py` against DB-GPT's
  own code, all OK).
- A first smoke (`smoke__fnxdbbH`) lacked the `get_columns` log the embeddings need; the launcher got it and the
  smoke ran again: 2026-12-10 15:44 UTC, `smoke__pVKro6z`, 38 s.
- 15:49–15:54 UTC: the 11 tasks, all exit 0, 37 s to 2 min 14 s each.
- `student_club-simple__WI881U2` called `read_file`, a synchronous tool the launcher didn't log; the launcher now
  wraps `FunctionTool.execute` too, the image was rebuilt, and the task ran again (15:56 UTC, job rec1b,
  `student_club-simple__b9qELpq`). The superseded recordings stay in `recordings/openrouter/`, outside the manifest.
- Spend: **$0.073** for all 14 recordings, the two superseded ones included (OpenRouter's `usage.cost`); the key's
  total was $5.31 after the run (other agents share it).

## Results

`python3 tools/verify.py --run 2026-12-10-dbgpt-rec1`: 12 of 12 as expected.

| Recording | Questions | Requests (chat + embed) | Tokens in / out | Cost | sql_query | Note |
|---|---|---|---|---|---|---|
| `smoke__pVKro6z` | 1 | 3 + 3 | 39,442 / 393 | $0.0015 | 1 | terminate as text |
| `superhero-simple__Nwxtmsf` | 1 | 2 + 3 | 26,245 / 1,086 | $0.0024 | 1 | |
| `superhero-moderate__LFA0ber` | 1 | 2 + 3 | 26,259 / 439 | $0.0008 | 1 | |
| `student_club-simple__b9qELpq` | 1 | 3 + 3 | 42,033 / 1,573 | $0.0032 | 1 | terminate's placeholder refused |
| `student_club-moderate__aBHhqID` | 1 | 2 + 3 | 27,859 / 239 | $0.0018 | 1 | |
| `toxicology-simple__YGnjBnn` | 1 | 2 + 3 | 25,380 / 343 | $0.0006 | 1 | |
| `toxicology-moderate__kLvAOxv` | 1 | 4 + 3 | 54,504 / 18,108 | $0.0125 | 5 | parallel calls; `sql_query` as text with JSON input |
| `california_schools-simple__NSR3t4W` | 1 | 2 + 11 | 29,618 / 1,038 | $0.0025 | 1 | field chunks (columns over 512 characters) |
| `california_schools-moderate__quQrVO8` | 1 | 2 + 11 | 29,722 / 1,069 | $0.0026 | 1 | field chunks |
| `formula_1-simple__7msUjag` | 1 | 3 + 4 | 45,157 / 555 | $0.0026 | 1 | |
| `formula_1-moderate__q8rwR7z` | 1 | 10 + 4 | 166,312 / 17,775 | $0.0239 | 6 (2 failed) | 10 rounds; 5 text replies, a made-up action, `sql_query` without `sql` |
| `memory__aGq6bVz` | 2 | 9 + 3 | 116,384 / 1,331 | $0.0045 | 6 (1 failed) | the first question's answer as history; `no_step` once |

All TOKEN- and WIRE-IDENTICAL with every request byte-identical. OpenRouter streamed `reasoning_details` in every
reply; DB-GPT sent none back. GLM never hit `max_tokens` 16384 (largest output 18,108 tokens over four replies). In
11 of 44 replies GLM answered in DB-GPT's text ReAct form instead of calling a function, imitating how the memory
shows earlier rounds. The context stayed in its normal state (largest request 17,663 prompt tokens). Not reached:
context management past normal, persisted results, null streams, SDK retries, the round and time limits,
sub-agents, the report agent, Python.

## For the user

- The job folders on the PC (`~/mouseion/dbgpt/jobs/dbgpt-0.8.3-{smoke,smoke2,rec1,rec1b}/`) keep each trial's
  `work/`, `dbgpt.out` and the SSE streams (`sse-<i>.txt`); only `mouseion-world.jsonl` was copied here.
- The choices (the agent path, the built-in example databases, embeddings through OpenRouter) are in
  `harnesses/dbgpt/0.8.3/NOTES.md`.
- During this entry's set-up (earlier the same day) a broad `pkill` of mine stopped both recording proxies on the
  homeserver for about 20 minutes (15:11–15:31 UTC); both were restarted and the other recording sessions told.
