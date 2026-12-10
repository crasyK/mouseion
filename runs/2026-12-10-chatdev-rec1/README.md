# ChatDev 2.2.0, recording run 1 (2026-12-10)

Specialized round 2, batch 4 (decision 35; brief `docs/briefs/specialized-round2-entry.md`; the user chose ChatDev
2.0 over MetaGPT). ChatDev v2.2.0's own `run.py` on its `ChatDev_v1` workflow (the software company: CEO, CPO,
Programmer, Code Reviewer, Software Test Engineer), on the gaming PC, made a smoke and 10 small command-line programs
through the OpenRouter recording proxy; the rebuild (`harnesses/chatdev/2.2.0/`) replays all 11 recordings TOKEN- and
WIRE-IDENTICAL (6 whole runs, 5 as far as recorded), 1,317 of 1,317 requests byte-identical.

## Setup

| | |
|---|---|
| ChatDev | github.com/OpenBMB/ChatDev tag `v2.2.0`, commit `3c72d860`, tarball sha256 `1b99bb7e…6d6a` (checked by the Dockerfile's `ADD --checksum`) |
| Libraries | `requirements-lock-py312.txt`: the tag's `uv.lock` exported (openai 2.26.0, httpx 0.28.1, pydantic 2.12.5), less pycairo/rlpycairo (need cairo headers; only an unused PDF export imports them) and ddgs/primp (gone from PyPI, 404; nothing imports them), plus uv 0.10.12 (the last uv before the release) for ChatDev's uv tools; `--require-hashes --no-deps` |
| Image | `Dockerfile`: `python:3.12-slim@sha256:5b5fe805d367…`, ChatDev at `/opt/chatdev` with `WareHouse/` and `logs/` linked into the trial's `/out/work`; image `sha256:aed7aadb34eb…f4b6`; an unprivileged user |
| Launcher | `mouseion_chatdev.py`: writes the model into the nine `name: gpt-4o` of a copy of ChatDev_v1.yaml (nothing else changes), runs `run.py --path <copy> --name <task>` with the task on stdin, and logs `mouseion-world.jsonl` (`research/chatdev-versions/world.md`): node starts and ends, every function tool's arguments and return value or exception, every uv subprocess raw |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789` (Responses translated to Chat Completions); ChatDev sends `temperature: 0.7`, `tool_choice: auto`, no output limit or reasoning setting |
| Sandbox | `sandbox.sh`: internal Docker network `mouseion-chatdev-sbx` (no route out), placeholder `API_KEY`, `BASE_URL` = the key forwarder `keyfwd.py` (alias `proxy`), uv offline (`UV_OFFLINE=1`, `UV_PYTHON_DOWNLOADS=never`); `check-sandbox.sh` passed before both jobs; `key_in_out` 0 in all 11 trials; 1 CPU and 2 GB per container. The programs ChatDev's agents wrote and ran (uv run, uv add, uv lock) ran only there |
| Tasks | `tasks.json`: smoke (a Fibonacci printer) + 10 tiny CLI programs in ChatDev's prompt style (BMI, password generator, unit converter, word frequencies, todo list, Caesar cipher, primes, guessing game, calculator, Roman numerals) |
| Budget | `budget_guard.py` on the homeserver: a trial whose recording passed **$0.15** (OpenRouter's own `usage.cost`) had its container removed; ChatDev itself unchanged (README "For the user") |

## The run

```
# on recording-pc (~/mouseion/chatdev/run holds this folder's files)
ONLY=smoke JOB=chatdev-2.2.0-smoke ./record-chatdev.sh    # the smoke (guard at $0.30)
./record-chatdev.sh                                        # the 10 tasks, 2 at a time
# on the homeserver, beside it
python3 budget_guard.py --job chatdev-2.2.0-rec1 --cap 0.15
# then the world logs next to the recordings, and the replays
scp recording-pc:mouseion/chatdev/jobs/<job>/<trial>/mouseion-world.jsonl recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run chatdev
```

- The static check first (`harnesses/chatdev/2.2.0/checks/first_check.py`: ALL OK).
- 09:01–09:11 UTC: the smoke (`smoke__7YVhcuE`), the whole workflow in 10 minutes; replayed identical before the
  main job started.
- 09:12–10:31 UTC: the 10 tasks; five ran to the end (exit 0), five were stopped by the guard at $0.15.
- Spend: **$1.54** for the 11 recordings (OpenRouter's `usage.cost`); the key is shared with other agents.

## Results

`python3 tools/verify.py --run chatdev`: 11 of 11 as expected.

| Recording | End | Requests | Tokens in / out | Cost | Nodes | Tool calls | uv commands | Last node started |
|---|---|---|---|---|---|---|---|---|
| `smoke__7YVhcuE` | whole | 100 | 1,658,318 / 76,641 | $0.095 | 24 | 218 (65 errors) | 58 | FINAL |
| `bmi__ocX2kzz` | whole | 114 | 2,091,332 / 105,934 | $0.131 | 29 | 305 (9 errors) | 107 | FINAL |
| `password__wGzzVqG` | whole | 101 | 2,123,361 / 122,929 | $0.119 | 24 | 237 (8 errors) | 93 | FINAL |
| `units__HAQXZM2` | stopped | 153 | 3,936,221 / 125,318 | $0.154 | 14 | 297 (31 errors) | 87 | Programmer Code Review |
| `wordfreq__lXYFDl6` | whole | 109 | 2,907,734 / 97,808 | $0.145 | 24 | 240 (42 errors) | 60 | FINAL |
| `todo__vEHdW2k` | stopped | 157 | 4,572,651 / 104,777 | $0.154 | 9 | 236 (57 errors) | 64 | Programmer Code Review |
| `caesar__fon8AXx` | whole | 172 | 3,613,213 / 109,327 | $0.137 | 24 | 306 (61 errors) | 75 | FINAL |
| `primes__dKYm22A` | stopped | 94 | 6,674,506 / 80,462 | $0.155 | 5 | 145 (2 errors) | 44 | Programmer Code Complete |
| `guess__miZlMVm` | whole | 111 | 2,235,761 / 173,714 | $0.150 | 29 | 249 (6 errors) | 38 | FINAL |
| `calculator__6QvZUQT` | stopped | 111 | 2,154,018 / 207,387 | $0.152 | 17 | 252 (5 errors) | 64 | Code Reviewer |
| `roman__aO4RaZf` | stopped | 95 | 3,720,490 / 134,713 | $0.150 | 9 | 195 (37 errors) | 47 | Programmer Code Review |

Tokens are the proxy's `usage` (input counts the cached prefix; OpenRouter bills cached input lower, so the cost is
below the list price). All replays are TOKEN- and WIRE-IDENTICAL (the five stopped ones as far as recorded), every
request byte-identical. Covered by the recordings: the whole workflow (code complete, code review, test, manual
phases; 24–29 nodes), every one of the eleven tools, the ported uv tools on real outcomes (failed `uv add` offline,
`uv run` of the programs, `timeout_seconds` as a string), tool errors (the uv tools' own and the file tools'),
reasoning items sent back inside tool loops (every request), and:
- **the race of parallel start nodes:** in `guess` and `primes` the task and the coding prompt reached Programmer
  Coding in the other order; the world log can't show it (ChatDev delivers a result when its thread's future is
  collected), so the replay takes the order whose request the recording has (`graph.arrangements`, reported);
- **the SDK's resend:** in `todo` (282 s) and `guess` (358 s) an answer outlasted ChatDev's 300 s client time-out and
  the OpenAI SDK sent the same bytes again; the replay recognises a later identical request that arrived before the
  first's answer was done;
- **a symbolic link:** in `guess` and `roman` the model ran `uv_run` on `.venv/bin/python`, which ChatDev's
  `resolve()` follows out of the workspace (a `ValueError`); the port takes where links lead from the world log.
Not reached: the 50-round tool loop limit, a uv time-out, malformed arguments, an unknown tool (the static check
covers them), ChatDev's Chat Completions fallback and retries after a failed answer (not covered).

## For the user

- **The budget, a decision of mine to check.** ChatDev_v1 has no budget: tool loops run to 50 rounds, six agents
  keep their whole history (requests reach 100k+ tokens), and reasoning items go back inside each loop; a whole run
  cost $0.10–0.15 here, and some runs go on far longer. I kept ChatDev as released and stopped trials from outside at
  $0.15 (the conservative option: nothing in ChatDev changes, the five stopped recordings are true prefixes but don't
  reach the test and manual phases). Other options: lower the workflow's loop counters (a modified ChatDev_v1: whole
  runs, cheaper), or a larger cap (more spend). The total, $1.54, is above the brief's ~$1 aim and under the $2 stop.
- **`tool_loop_limit` doesn't work in 2.2.0** (`harnesses/chatdev/2.2.0/NOTES.md`), so it couldn't serve as a budget.
- The job folders on the PC (`~/mouseion/chatdev/jobs/chatdev-2.2.0-{smoke,rec1}/`) keep each trial's `work/`
  (the program ChatDev wrote in `WareHouse/`, its logs) and `chatdev.out`; only the world logs were copied here.
