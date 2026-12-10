# Prospero 0.24.0, recording run 1 (2026-12-10)

Specialized round 2, batch 4 (decision 35). `prospero run` (the batch mode; no GUI, no Xvfb) in Harbor's task
containers through our own wrapper (`mouseion_prospero.py`; no adapter exists), on the gaming PC; model
`z-ai/glm-5.3-flash` through the OpenRouter proxy (`192.0.2.1:8789/r/<trial>/v1`). Rebuild:
`harnesses/prospero/0.24.0/`; research: `research/prospero-versions/`.

## Setup

| | |
|---|---|
| Harness | Prospero 0.24.0 release binary (`prospero-0.24.0-linux-x86_64.tar.gz`, sha256 `89ffa830…a0`, checked on the PC and in each container) |
| Config | `~/.config/prospero/prospero.ini`: endpoint `proxy` (trial URL, `key = env:MOUSEION_PROXY_KEY`), `[model z-ai/glm-5.3-flash] effort = high, effort_as = reasoning.effort`; all else Prospero's defaults |
| Where it runs | in the task container, cwd = the task's working directory |
| Harbor | `-n 2`, `--agent-timeout-multiplier 3`, Terminal-Bench 2.1 tasks as in the coding rounds |
| Jobs (PC) | `~/mouseion/tb/jobs/prospero-0.24.0-smoke/`, `…-rec1/` |
| Record | `record-prospero.sh` (`JOB=…`, `ONLY="task …"` to narrow) |
| World | `make_world.py <job dir> recordings/openrouter` → `<trial>.world.jsonl` (Prospero's session log and each shell command's raw output, from `agent/home.tgz`) |

## The run

| Trial | Chat requests | Largest prompt | Reward | Replay |
|---|---|---|---|---|
| fix-git__MDkCBAY (smoke) | 10 | 8034 | 1 | TOKEN-IDENTICAL, 10/10 bytes, WIRE-IDENTICAL |
| cobol-modernization__Y2sP3CY | 20 | 35371 | 1 | TOKEN-IDENTICAL, 20/20, WIRE |
| constraints-scheduling__hYgSe2m | 3 | 8924 | 1 | TOKEN-IDENTICAL, 3/3, WIRE |
| fix-git__a5rYGou | 8 | 7346 | 1 | TOKEN-IDENTICAL, 8/8, WIRE |
| log-summary-date-ranges__8yDPT2M | 4 | 5506 | 1 | TOKEN-IDENTICAL, 4/4, WIRE |
| nginx-request-logging__7vp2fZT | 10 | 7103 | 0 | TOKEN-IDENTICAL, 10/10, WIRE |
| openssl-selfsigned-cert__EMHL7qW | 7 | 6714 | 1 | TOKEN-IDENTICAL, 7/7, WIRE |
| overfull-hbox__QZEDZQH | 20 | 22378 | 1 | TOKEN-IDENTICAL, 20/20, WIRE |
| polyglot-c-py__QsgcdzQ | 12 | 12018 | 1 | TOKEN-IDENTICAL, 12/12, WIRE |
| regex-log__WxPnA9S | 11 | 15965 | 1 | TOKEN-IDENTICAL, 11/11, WIRE |
| sqlite-db-truncate__kbDgxtJ | 9 | 14398 | 1 | TOKEN-IDENTICAL, 9/9, WIRE |

`python3 tools/verify.py --run prospero`: 11 of 11 as expected, 114 of 114 chat requests byte-identical; the wire
verdict includes each recording's `GET /v1/models` first. 67 shell results were rebuilt from raw output (the run time
from Prospero's logged clock); 46 other tool results came from the recordings. GLM-5.3-flash solved 10 of 11
(nginx-request-logging failed). Spend: **$0.082** (sum of the recordings' `usage.cost`). Every `prospero run` exited
0. Not exercised by the recordings: nudges of any kind, the repeat guard, notices, argument repair or check failures,
compaction. The static check covers all but compaction through the real binary.

## For the user

The conservative option was taken in each case.

1. **The proxy key is in the task container's environment** (`env:MOUSEION_PROXY_KEY`, Prospero's own way of reading
   a key), so model-run commands could read it. This is the same as in every coding round. No other option without
   changing Prospero.
2. **Only shell results are rebuilt from raw world answers.** read, write, edit, grep, glob and todo_write are
   Prospero's own C++ file code. Their results come from the recording, which makes this a weaker world check than
   little-coder's. Porting them is possible if you want it.
3. **No context length in prospero.ini.** Prospero doesn't read OpenRouter's `context_length`, so it never compacts
   and has no step limit (as shipped). Setting `[model] context` would make it compact, but that would be a
   configuration Prospero's users would have to choose.
4. **Each recording holds OpenRouter's whole model list** (~870 kB), because Prospero asks for it before the first
   request.
