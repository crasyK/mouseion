# little-coder 1.20.0, recording run 1 (2026-12-10)

Specialized round 2, batch 1 (decision 35). little-coder's own Harbor adapter, wrapped
(`mouseion_little_coder.py`), on the gaming PC; model `z-ai/glm-5.3-flash` through the OpenRouter proxy
(`192.0.2.1:8789/r/<trial>/v1`). Rebuild: `harnesses/little-coder/1.20.0/`; research:
`research/little-coder-versions/`.

## Setup

| | |
|---|---|
| Harness | little-coder 1.20.0 (npm tarball, sha-checked), pi 0.83.0, all 31 extensions, TB mode, `MAX_TURNS=40` |
| Where pi runs | controller container `mouseion/little-coder:1.20.0-rec1` (`Dockerfile`), cwd `/work`; its file list `controller-fs.txt.gz`, `docker diff` per trial in `fs-diff/` |
| Where commands run | Harbor's task containers, through the adapter's shell proxy (`environment.exec`) |
| Model | `llamacpp/z-ai/glm-5.3-flash` (`models.json`: window 32768, max tokens 4096, reasoning), effort `medium` (pi's default; the adapter sets none), temperature 0.3 (benchmark profile) |
| Permission mode | `accept-all` (wrapper change 3) |
| Harbor | `-n 2`, `--agent-timeout-multiplier 3`, Terminal-Bench 2.0 tasks as in `runs/2026-11-25-pi-rec1/` |
| Jobs (PC) | `~/mouseion/tb/jobs/little-coder-1.20.0-smoke/`, `…-rec1/`; image info in `…-rec1-image/` |
| Record | `record-little-coder.sh` (`JOB=…`, `ONLY="task …"` to narrow) |

## The run

| Trial | Requests | Largest prompt | Reward | Replay |
|---|---|---|---|---|
| fix-git__4FUiLr7 (smoke) | 6 | 3254 | 1 | TOKEN-IDENTICAL, 6/6 bytes |
| cobol-modernization__7a4rKxK | 8 | 7458 | 1 | TOKEN-IDENTICAL, 8/8 |
| constraints-scheduling__26aA96g | 4 | 5434 | 1 | TOKEN-IDENTICAL, 4/4 |
| fix-git__HqEr8aP | 7 | 3794 | 1 | TOKEN-IDENTICAL, 7/7 |
| log-summary-date-ranges__wuYsNYw | 3 | 4904 | 1 | TOKEN-IDENTICAL, 3/3 |
| nginx-request-logging__vmWYWKo | 4 | 3269 | 0 | TOKEN-IDENTICAL, 4/4 |
| openssl-selfsigned-cert__dVx7QnM | 3 | 3196 | 1 | TOKEN-IDENTICAL, 3/3 |
| overfull-hbox__rLihZJg | 13 | 10158 | 1 | TOKEN-IDENTICAL, 13/13 |
| polyglot-c-py__7WTUBmX | 4 | 3678 | 1 | TOKEN-IDENTICAL, 4/4 |
| regex-log__9AVn723 | 15 | 12621 | 1 | TOKEN-IDENTICAL, 15/15 |
| sqlite-db-truncate__kFeBuSL | 16 | 13039 | 1 | TOKEN-IDENTICAL, 16/16 |

`python3 tools/verify.py --run little-coder`: 11 of 11 as expected. Every tool result was rebuilt from the raw execs
in the world log (`recordings/openrouter/<trial>.world.jsonl`). Each recording also holds the two startup probes
(`GET /props`, `GET /v1/models`, 401), not compared. Spend: **$0.031** (sum of the recordings' `usage.cost`; 499k
prompt, 29.5k completion tokens). What the recordings exercised: the plain loop, knowledge-inject (3 trials), the
clamp at 4096; no steer, follow-up, guard, cut-off reply, thinking abort or compaction (the static check covers
those through little-coder's own code).

## For the user

Design decisions; the conservative option was taken in each.

1. **Permission mode.** The adapter sets none, and 1.20.0's gate (`auto`) refuses most shell commands, the only tool
   in TB. Options: (a) accept-all, as little-coder's README and its other benchmark runners do (taken);
   (b) the adapter as shipped, which would mostly record refusals. Recommendation: (a).
2. **Reasoning effort.** The round says "high where the harness sets one"; little-coder's adapter sets no thinking
   level, so pi's default `medium` went out. Options: keep the harness's default (taken) or pass `--thinking high`.
   Recommendation: keep.
3. **Context window and the probes.** `models.json` declares 32768 (little-coder's size for small local models);
   the `llamacpp` key form `"$LLAMACPP_API_KEY"` makes little-coder's own probes send the literal string, so they get
   401 and the declared window stays (pi's chat requests resolve the key and work). With a working probe the window
   would come from the proxy's model list (GLM's own, much larger), changing the output clamp and when compaction
   fires. Options: (a) as recorded (taken; also keeps every run on the same window); (b) a literal key in
   `models.json` so the probes succeed; (c) a larger declared window. Recommendation: (a) for this round; (c) only if
   a compaction recording is wanted.
4. **No compaction recorded.** context-watchdog would compact at 26214 tokens; the largest prompt was 13039. The
   copy doesn't port pi 0.83's compaction yet (its replay says where it would fire). Recording one needs longer
   tasks or a smaller declared window. Recommendation: leave it unless the compaction proof wants this entry.
5. **pi in a controller container** (wrapper change 1), so the write guard and project-context read a known file
   tree, not the PC's. The adapter itself runs pi beside Harbor. Recommendation: keep.
6. **Task containers' network.** Model-written commands run in Harbor's task containers with their usual network,
   as in the coding rounds; they hold no proxy key (the key is only in the controller container's env). The round's
   rule asks for no egress except the proxy. Restricting Harbor's task networks wasn't tried, as it would break tasks
   that install packages. Your call whether that's acceptable for TB entries.
7. **The adapter's 3 s after `agent_end`.** A follow-up after a thinking abort, or pi's post-run compaction, would
   send one more request in that window; the copy models the follow-up and ends there.
8. Fast mode and keepawake on the PC were left alone.
