# GPT-Researcher 3.8.0, recording run 1 (recorded 2026-12-10)

**Goal:** the first recordings of the original GPT-Researcher (PyPI 0.17.0 = release v3.8.0, `research_report`), to
replay through the rebuild (`harnesses/gpt-researcher/3.8.0/run.py replay --world …`) for two verdicts:
token-identical (every chat request) and wire-identical (the recorded requests in the recorded order; GPT-Researcher's
model requests never overlap, its searches do). Not a scored study: answers aren't decrypted, nothing is compared.
Specialized round 2, batch 3 (decision 35).

**Decisions for the user** (`harnesses/gpt-researcher/3.8.0/NOTES.md`, "For the user"): no embeddings (the default
keyword filter), BrowseComp-Plus's search as the custom retriever (snippets, synthetic URLs), `research_report`, no
reasoning effort. The files take the conservative option of each.

## Setup

| Item | Value |
|---|---|
| Harness | GPT-Researcher, PyPI `gpt-researcher` 0.17.0 (commit `597a99e2ef87`, Apache 2.0), dependencies at `constraints.txt` (uv resolution, exclude-newer 2026-12-10: langchain-openai 1.8.8, openai 3.66.0, json-repair 0.64.10, langchain-text-splitters 1.2.0), started as its README's PIP example (`gptr_run.py`), nothing changed |
| No Harbor | one Docker container per question (`Dockerfile`, `research/gpt-researcher-versions/wrapper.md`) |
| Image | `python:3.12.13-slim-bookworm@sha256:4766d8b5…`; BrowseComp-Plus `046949032b03` in its Python 3.10 venv, JDK 21, Qwen3-0.6B tokenizer (Open Deep Research's recipe); tag `mouseion/gptr:3.8.0-rec1`; its id in each job's `image.txt` |
| Model | `z-ai/glm-5.3-flash` on OpenRouter for FAST, SMART and STRATEGIC (`openai:z-ai/glm-5.3-flash`), Chat Completions through the recording proxy `http://192.0.2.1:8789/r/<trial>/v1` (`OPENAI_BASE_URL`), recordings in `recordings/openrouter/` |
| Key | the sandbox: a placeholder `OPENAI_API_KEY` in the container; the key forwarder (`keyfwd.py`) adds the proxy key; `check-sandbox.sh` proves it before the first trial (`sandbox-check.txt`), each trial's output is searched for the key (`trial.json` `key_in_out`) |
| Reasoning | none sent (GPT-Researcher sends `reasoning_effort` only for the OpenAI models it lists); OpenRouter's default for the model applied |
| Settings | GPT-Researcher's defaults except `RETRIEVER=custom`, `RETRIEVER_ENDPOINT`, the three LLMs; `container-run.sh` refuses to start if any other setting is in the environment. Output limits: 4000 (agent), none (sub-queries), 12000 (report) |
| World | BrowseComp-Plus's own `search` tool (BM25 over `Tevatron/browsecomp-plus-indexes` @ `b3f37f70c338`, `bm25/`, k 5, 512-token snippets) behind GPT-Researcher's custom-retriever contract (`bcp_retriever_server.py`), on 127.0.0.1:8000 in the container; the index and questions are Open Deep Research's on the PC (`~/mouseion/odr`) |
| Tasks | 1 smoke (our question, in `tasks.json`) + the 10 BrowseComp-Plus questions of Open Deep Research's run (`tasks.json`) |
| Concurrency, limits | 2 trials at once, 2 CPUs and 6 GB each, 30 minutes per trial |
| World log | `<trial>/mouseion-world.jsonl`: start (both dates, question, settings, versions), every search exchange, end (error, agent, role, context, report) |
| Out | `~/mouseion/gptr/jobs/<job>/<trial>/` on the PC: `mouseion-world.jsonl`, `report.md`, `trial.out`, `retriever.out`, `trial.json` |

### The questions

As for Open Deep Research (its README, "The questions"): decrypted on the PC only, never committed; the recordings
and world logs contain them and stay local. Hashes (sha256 of the question text, `questions-sha256.json`):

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
mkdir -p ~/mouseion/gptr-rec1 && scp <this folder's files> recording-pc:~/mouseion/gptr-rec1/
cd ~/mouseion/gptr-rec1
ONLY=smoke JOB=gptr-3.8.0-smoke ./record-gptr.sh   # builds the image if missing
./record-gptr.sh                                   # the 10 questions, 2 at a time
```

Needs Open Deep Research's data in `~/mouseion/odr` (else the script downloads the index, 2.2 GB, and the dataset).

## How to replay

Copy each trial's `mouseion-world.jsonl` next to its recording as `<trial>.world.jsonl`, then on the homeserver:

```
.venv/bin/python harnesses/gpt-researcher/3.8.0/run.py replay recordings/openrouter/<trial>.jsonl \
    --world recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run gpt-researcher      # every recording of this run (manifest.json)
```

## The run

Image built 2026-12-10 on the gaming PC (`mouseion/gptr:3.8.0-rec1`); sandbox check passed before each job; no
trial's output holds the key. Smoke `smoke__3aDUUM1` 07:51–07:53 UTC (job `gptr-3.8.0-smoke`), the 10 questions
07:55–09:10 UTC (job `gptr-3.8.0-rec1`), 2 at a time, while other Mouseion jobs used the PC. 107 model requests in
all. Spend ≈ $1.01 by the recordings' `usage.cost` (plus bcp-1089's cut-off last request).

What GPT-Researcher met with this model (OpenRouter's default reasoning for GLM 5.3 Flash; GPT-Researcher sets no
effort):

- **The agent's 4000 tokens are often all reasoning** (`finish_reason: length`, empty content): 39 of 46 agent
  requests. GPT-Researcher asks again up to ten times; bcp-413, bcp-673 and bcp-1089 used all ten and went on with
  its default agent.
- **The sub-queries have no output limit;** GLM reasoned up to OpenRouter's 131,072-token cap on some. GPT-Researcher's
  own 300 s deadline (`LLM_TIMEOUT`) dropped such answers (bcp-413 twice, bcp-481 once, bcp-1089 four
  times), though they completed at the proxy.
- **The report's 12,000 tokens are sometimes all reasoning** (empty answer, asked again). bcp-513 used all ten, then
  GPT-Researcher's fallback (the role prompt in the user message), whose first answer was the report.
- **bcp-1089 was cut by the run's 30-minute trial limit** (exit 124) in its fifth sub-query attempt: every try ran
  past 300 s. Finishing it would have taken ten tries and then the fallbacks, about an hour and $1 more; not re-run
  (budget). Its world log has no end line.

Every other trial ended with a report (exit 0).

## Results

**11 of 11 recordings replay as expected** (`manifest.json`; `python3 tools/verify.py --run gpt-researcher`,
2026-12-10): smoke and 9 questions TOKEN- and WIRE-IDENTICAL, every request byte-identical, the copy's research
context, role and report equal to GPT-Researcher's (the world log's end line); bcp-1089 TOKEN- and WIRE-IDENTICAL AS
FAR AS RECORDED (15 of 15 requests byte-identical). 107 of 107 requests byte-identical.

Two of GPT-Researcher's behaviours first met in these recordings were added to the copy before the verdicts above
(static check scenarios for both): its 300 s deadline (the replay reads a dropped answer from the recording's timing,
`wire.timed_out`) and the report's fallback (`retry` with `replace_context`). The sub-query fallbacks
(`max_tokens` 8000, then SMART) were never reached and stay not covered.
