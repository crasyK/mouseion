# DeerFlow 2.2.0, recording run 1 (2026-12-10)

**Goal:** recordings of the original DeerFlow 2.0 (lead agent, embedded client) on the BrowseComp-Plus world, to
replay through the rebuild (`harnesses/deerflow/2.2.0/run.py replay --world …`) for two verdicts: token-identical
(every chat request) and wire-identical (the recorded requests in the recorded order). Not a scored study: answers
aren't decrypted, nothing is compared. Specialized round 3 (decision 39).

**Status:** done. The smoke (job `deerflow-2.2.0-smoke2`) and the 10 questions (job `deerflow-2.2.0-rec1c`, after the
proxies came back) are recorded directly with the thread id and message ids logged; all 11 replay token- and
wire-identical, every request byte-identical. The first job's offline reruns (`checks/first_check.py`) stepped aside
from the manifest; the static check still runs on that job. Recursion limit 100 as shipped (decision 40).

## Setup

| Item | Value |
|---|---|
| Harness | DeerFlow, github.com/bytedance/deer-flow tag `v2.2.0` = `58fc5bd5b8e6` (MIT), backend at its `uv.lock` (`uv sync --frozen --no-dev`), run by `deerflow_run.py` as the README's embedded client; nothing of DeerFlow changed |
| Config | `config.example.yaml` as shipped plus two edits (`deerflow_run.py` docstring): the model (DeerFlow's own GLM-5.3-Flash example profile pointed at the proxy) and the SearXNG search entry pointed at the BrowseComp-Plus stand-in. DeerFlowClient defaults: thinking on, subagents off, plan mode off, recursion limit 100 |
| Versions | deerflow-harness 2.2.0, langchain 1.3.14, langchain-core 1.4.9, langchain-openai 1.2.1, langchain-deepseek 1.0.1, langgraph 1.2.9, openai 2.32.0 (each world log's start line) |
| Image | `python:3.12.13-slim-bookworm@sha256:4766d8b5…`, BrowseComp-Plus `046949032b03`, JDK 21 (`Dockerfile`); tag `mouseion/deerflow:2.2.0-rec1`; the 10 questions' (rec1c) `sha256:13235c305707…`, rebuilt from the same files as `sha256:f4e44aa819da…` (adds `dns_probe`); the first job's `sha256:403a8079a6e7…`, the smoke's `sha256:8b25ba78566d…` |
| Model | `z-ai/glm-5.3-flash` on OpenRouter, Chat Completions through the recording proxy `http://192.0.2.1:8789/r/<trial>/v1`; recordings in `recordings/openrouter/` |
| Key | a placeholder key in the container; `keyfwd.py` adds the proxy key; `check-sandbox.sh` proves it before the first trial; each trial's output is searched for the key (`trial.json` `key_in_out`: 0 in every trial) |
| World | BrowseComp-Plus's BM25 search (`Tevatron/browsecomp-plus-indexes` @ `b3f37f70c338`, k 5) behind SearXNG's JSON API (`bcp_searxng_server.py`, 127.0.0.1:8088 in the container), as Open Deep Research's run; titles and `https://browsecomp-plus.invalid/doc/<docid>` URLs are the stand-in's. No other egress: `web_fetch` gets Jina's connect error |
| Tasks | 1 smoke (our question, `tasks.json`) + the 10 BrowseComp-Plus questions of Open Deep Research's run |
| Limits | 2 trials at once, 2 CPUs and 6 GB each; the spending guard stops a trial at 40 answered model requests or 30 minutes (never reached: at most 9 requests, about 5 minutes) |
| World log | `<trial>/mouseion-world.jsonl`: start (dates, question, thread id, `dns_probe`, config hash, versions), every search, `state` lines (message ids per change, summary text), end (error, title, answer, messages) |
| Out | `~/mouseion/deerflow/jobs/<job>/<trial>/` on the PC |

### The questions

As for Open Deep Research: decrypted on the PC only, never committed; recordings and world logs hold them and stay
local. sha256 of the question text (`questions-sha256.json`):

| Task | sha256 |
|---|---|
| smoke | `066e2eeeb7be079b36046c6f4880eba13eed206841784ce89c313ba589c7aad9` |
| bcp-244 | `8b93fe68d84741a217eacaaf10b004ba93e96c27230393c0e0e401ae316828ba` |
| bcp-413 | `5f0d5408c4d4865b75d3c700eef7d304c8232ea9f2ba3398f63b82ea8335e222` |
| bcp-481 | `0df570cd7cd547301d4c3912e3905cf2fb7ea24edd4f526b0125d9af17e884d4` |
| bcp-502 | `3afc0c37b1cc8a44643d4b44a2930c3a678d2973d675ce1de71695d3af4e3da4` |
| bcp-513 | `c863b81b4999bc0563a454f4ed0a94cf02eb6ac5b9ab5fa2881cf4005f5f3734` |
| bcp-673 | `2a49504353604b329659a86e7f196ed6ce470e24345ad789dc9bf7a4c6126c61` |
| bcp-747 | `706f8130aba381b6964d582169fc1ae53349f4f148d35437b66a88a009e7f05a` |
| bcp-769 | `3d05029ef53a95f7681c43b1e5abe91c9845888f567a421249c3a65799339930` |
| bcp-876 | `39ccb7fab749869cd6b1c79acd4d6d6ac307c543fc00d1a2b70b6e8e6b45d3af` |
| bcp-1089 | `8ad277ef0b725ea229d22c617f8f9c3d4142f72dac4d4df8bfe4dcc9a63214e5` |

## How to run (on the PC)

```
cd ~/mouseion/deerflow-rec1          # this folder, copied
docker build -t mouseion/deerflow:2.2.0-rec1 .
ONLY=smoke JOB=deerflow-2.2.0-smoke3 ./record-deerflow.sh
JOB=deerflow-2.2.0-rec1c ./record-deerflow.sh
```

Then copy each trial's `mouseion-world.jsonl` to `recordings/openrouter/<trial>.world.jsonl` and add the trials to
`manifest.json`.

## How to replay

```
.venv/bin/python harnesses/deerflow/2.2.0/run.py replay recordings/openrouter/<trial>.jsonl --world recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run deerflow
```

## The run

| Job | Image | What | Outcome |
|---|---|---|---|
| `deerflow-2.2.0-smoke` | `6af0e9de…` | smoke `smoke__GwafkOm` | answered; the world log has no thread id or message ids |
| `deerflow-2.2.0-rec1` | `403a8079…` | 10 questions | all 10 recorded; every one ended in `GraphRecursionError` after 7 model calls (no answer); no thread id or message ids in the world logs |
| `deerflow-2.2.0-smoke2` | `8b25ba78…` (ids logged) | smoke `smoke__32PmWDj` | answered; **token- and wire-identical** |
| `deerflow-2.2.0-rec1b` | `ed8926a1…` | 10 questions again | 502 from the proxy for every request after 15:11 UTC (both recording proxies stopped); no usable recording; job stopped |
| `deerflow-2.2.0-rec1c` | `13235c30…` (ids logged) | 10 questions, 15:52–16:07 UTC | all 10 recorded; 8 ended in `GraphRecursionError` after 7 model calls, bcp-876 and bcp-1089 answered (5 and 2 calls); sandbox check passed, `key_in_out` 0 in every trial; **all token- and wire-identical** |

The copy needs the thread id and message ids because DeerFlow's artifact handles hash them (`SPEC-DIFF.md` D2); a
`web_fetch` result needs the name-lookup error text, which differs between the sandbox (`[Errno -3]`) and offline
(`[Errno -2]`), so the final image logs it (`dns_probe`). The first job's recordings stay in
`recordings/openrouter/` as the input of the static check; the copy refuses them (no thread id).

**rec1c brought one new path:** in bcp-769 the model first read a skill DeerFlow ships
(`read_file /mnt/skills/public/deep-research/SKILL.md`), which the copy didn't cover. Added (`run.py`, `deerflow.py`):
`read_file` answers a shipped skill file from DeerFlow's text (`research/deerflow-versions/skills/`, only the files a
recording read), and DurableContextMiddleware's skill capture (`skill_context`: a successful read of a `SKILL.md` under
`/mnt/skills`, deduplicated by path, the last 8) renders "Active skills" in the durable-context message between the
summary and the artifact handles. The 11 offline reruns still replay identical with it.

**Offline reruns** (`checks/first_check.py`, files in `recordings/openrouter/deerflow-offline/`, out of the manifest
since rec1c): DeerFlow 2.2.0's own code with sockets blocked, the model answered in process with the first recordings'
answers in order and the searches answered from their world logs. Its requests equal the recorded ones except for the
`art_` handles (a new thread id) and the name-lookup error text.

## Results

`tools/verify.py --run deerflow`: **11 of 11 as expected**, all TOKEN-IDENTICAL and WIRE-IDENTICAL, every request
byte-identical.

| Recording | Chat requests | Summaries | Handles / outputs written | Searches | End | Cost |
|---|---|---|---|---|---|---|
| smoke__32PmWDj | 1 | 0 | 0 / 0 | 0 | answer | $0.0005 |
| bcp-244__hl8NRH1 | 8 | 1 | 6 / 6 | 6 | recursion limit | $0.0244 |
| bcp-413__ydCbGM5 | 9 | 2 | 1 / 1 | 11 | recursion limit | $0.0304 |
| bcp-481__8lzHTkk | 8 | 1 | 1 / 1 | 8 | recursion limit | $0.0380 |
| bcp-502__gw3u3Q6 | 9 | 2 | 1 / 1 | 12 | recursion limit | $0.0178 |
| bcp-513__k2Q6tzt | 8 | 1 | 2 / 2 | 10 | recursion limit | $0.0097 |
| bcp-673__5s51vWp | 8 | 1 | 1 / 1 | 8 | recursion limit | $0.0096 |
| bcp-747__eFA5d3a | 8 | 1 | 2 / 2 | 10 | recursion limit | $0.0149 |
| bcp-769__Ub5AzQG | 7 | 0 | 4 / 4 | 8 | recursion limit (a skill read) | $0.0111 |
| bcp-876__bIuMxR8 | 5 | 0 | 0 / 0 | 5 | answer | $0.0053 |
| bcp-1089__oRfS0ZU | 2 | 0 | 0 / 0 | 2 | answer | $0.0087 |

(Chat requests include the summary requests; 9 summaries, 18 externalized outputs and their handles in all.) Every
reply ended on `tool_calls` or `stop`, none on its length limit. Answers aren't scored. The static check
(`checks/first_check.py`, ALL OK on the first job) also catches a one-byte change in a request body, a search answer,
the thread id and a tool message id.

**Spend:** about $0.17 for rec1c's 10 questions (the costs in the recordings); about $0.39 for the whole run with the
first job and the smokes (the 502s cost nothing).

## For the user

1. **Resolved:** the proxies came back (15:30 UTC) and the 10 questions are recorded directly (rec1c); the offline
   reruns left the manifest.
2. **Resolved by decision 40:** the recursion limit stays 100 as shipped (the web UI sends 1000); 8 of the 10 questions
   end at it after 7 model calls without an answer.
3. The other settings questions (subagents and plan mode off, `web_fetch` failing in the sandbox, the stand-in's
   titles and URLs) are in `harnesses/deerflow/2.2.0/NOTES.md`, "For the user".
