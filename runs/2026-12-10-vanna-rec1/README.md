# Vanna 2.0.2, recording run 1 (2026-12-10)

Specialized round 2, batch 2 (decision 35; brief `docs/briefs/specialized-round2-entry.md`). Vanna's quickstart agent
with `OpenAILlmService`, on the gaming PC, answered a smoke and 12 BIRD dev questions (11 trials) through the
OpenRouter recording proxy; the rebuild (`harnesses/vanna/2.0.2/`) replays all 12 recordings TOKEN- and
WIRE-IDENTICAL, 92 of 92 requests byte-identical.

## Setup

| | |
|---|---|
| Vanna | PyPI `vanna` 2.0.2 (wheel sha256 `d54f0395…0553`), tag `v2.0.2`, commit `365d0617` |
| Libraries | `requirements-lock-py312.txt`: `vanna[openai]==2.0.2` locked to packages published by 2026-02-03 (openai 2.16.0, httpx 0.28.1, pandas 3.0.0, pydantic 2.12.5, plotly 6.5.2), installed with `--require-hashes --no-deps` |
| Image | `Dockerfile`: `python:3.12-slim@sha256:5b5fe805d367…`, the lock, the launcher, the world at `/tasks` (sha256s checked at build); image `sha256:628290ad052b…e221`; runs as an unprivileged user |
| Launcher | `mouseion_vanna.py`: the quickstart notebook's agent verbatim (four tools, groups, DemoAgentMemory, SimpleUserResolver, `AgentConfig()`), `OpenAILlmService(model, api_key, base_url)`; each message goes to `Agent.send_message` as admin@example.com, as the notebook's server would. Observers log sqlite3's raw answers, RunSqlTool's uuid4 draws, Plotly's outcome and each question's date to `mouseion-world.jsonl` (`research/vanna-versions/world.md`) |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789`; Vanna sends no temperature, max_tokens or effort |
| Sandbox | `sandbox.sh`: internal Docker network `mouseion-vanna-sbx` (no route out), a placeholder key; the key forwarder `keyfwd.py` (alias `proxy`, streams answers through) the only neighbour; `check-sandbox.sh` passed before both jobs; `key_in_out` 0 in every trial; 1 CPU and 2 GB per container |
| Tasks | `tasks.json` from `make_tasks.py`: BIRD dev (below), smoke + one `simple` and one `moderate` question on each of five databases + `memory` (two toxicology questions in one process) |

**BIRD** (Li et al., "Can LLM Already Serve as A Database Interface? A BIg Bench for Large-Scale Database Grounded
Text-to-SQLs", NeurIPS 2023; bird-bench.github.io) is CC BY-SA 4.0. `tasks.json` quotes 13 of its dev questions,
their evidence and gold SQL, under that licence; the databases are not committed (`make_tasks.py` rebuilds them from
`dev.zip`, which downloads without an account). Spider 1.0's databases need Google Drive, so BIRD was taken.

## The run

```
# on the homeserver: the world (scratch dir), then copy this folder and the world to the PC
python3 -I make_tasks.py <unpacked dev.zip> <world dir>
# on recording-pc (~/mouseion/vanna holds this folder's files, world/ beside them)
ONLY=smoke JOB=vanna-2.0.2-smoke ./record-vanna.sh     # the smoke
./record-vanna.sh                                       # the 11 tasks, 4 at a time
# on the homeserver: the port log next to each recording, then replay
scp recording-pc:mouseion/vanna/jobs/<job>/<trial>/mouseion-world.jsonl recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run 2026-12-10-vanna-rec1
```

- The static check first (`harnesses/vanna/2.0.2/checks/first_check.py`, all OK): the ports against the real
  libraries, five scenarios captured through this launcher against the KIT stub, three mutations caught.
- 2026-12-10 07:04:45 UTC: the smoke (`smoke__u28lkHs`, 7 s); its replay was identical before the main job started.
- 07:05:26–07:06:26 UTC: the 11 tasks, all exit 0, 9–33 s each.
- Spend: **$0.015** for Vanna's 12 recordings (OpenRouter's `usage.cost` in the streams); the key's total was $0.893
  after the run (other agents share it).

## Results

`python3 tools/verify.py --run 2026-12-10-vanna-rec1`: 12 of 12 as expected.

| Recording | Questions | Requests | Tokens in / out | Cost | Tool calls | Note |
|---|---|---|---|---|---|---|
| `smoke__u28lkHs` | 1 | 7 | 9,569 / 358 | $0.0012 | search 1, run_sql 4, save 1 | an sqlite error |
| `superhero-simple__V7q5BCn` | 1 | 6 | 8,956 / 466 | $0.0007 | search 1, run_sql 3, save 1 | cut at 1,000 |
| `superhero-moderate__PUc9Udl` | 1 | 7 | 10,009 / 551 | $0.0007 | search 1, run_sql 4, save 1 | an sqlite error |
| `student_club-simple__YpDj0hQ` | 1 | 6 | 8,531 / 1,415 | $0.0009 | search 1, run_sql 3, save 1 | |
| `student_club-moderate__RTvZuLR` | 1 | 7 | 10,827 / 430 | $0.0015 | search 1, run_sql 4, save 1 | |
| `toxicology-simple__33JGvBu` | 1 | 5 | 7,309 / 420 | $0.0004 | search 1, run_sql 2, save 1 | cut at 1,000 |
| `toxicology-moderate__ycA4QLj` | 1 | 7 | 14,013 / 4,504 | $0.0022 | search 1, run_sql 7, save 1 | parallel calls |
| `california_schools-simple__8uN0uHJ` | 1 | 10 | 18,677 / 1,042 | $0.0010 | search 1, run_sql 7, visualize 1, save 1 | an sqlite error, a chart |
| `california_schools-moderate__52p2YwB` | 1 | 10 | 18,964 / 889 | $0.0012 | search 1, run_sql 9 | the 10-round limit |
| `formula_1-simple__v5IIBUR` | 1 | 7 | 11,729 / 573 | $0.0011 | search 1, run_sql 4, save 1 | cut at 1,000 |
| `formula_1-moderate__g8ly0hF` | 1 | 10 | 24,699 / 3,520 | $0.0034 | search 1, run_sql 10 | the 10-round limit |
| `memory__lvYpJ1r` | 2 | 10 | 12,973 / 685 | $0.0008 | search 2, run_sql 4, save 2 | the second search found the first save (0.96) |

All TOKEN- and WIRE-IDENTICAL with every request byte-identical. OpenRouter streamed `reasoning_details` in every
reply (2,804 chunks); Vanna sent none back (no request mentions reasoning). Not reached in the recordings: argument
errors, unknown tools, malformed arguments, retries (the static check covers the first three and a 500/400).

## For the user

- The job folders on the PC (`~/mouseion/vanna/jobs/vanna-2.0.2-{smoke,rec1}/`) keep each trial's `work/` (the
  database copy, Vanna's CSV files) and `vanna.out`; only `mouseion-world.jsonl` was copied here.
- The choices (asked as admin, the memory task, the date) are in `harnesses/vanna/2.0.2/NOTES.md`.
