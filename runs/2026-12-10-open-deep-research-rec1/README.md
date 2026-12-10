# Open Deep Research 1b7d2e8, recording run 1 (prepared 2026-12-09, not run)

**Goal:** the first recordings of the original Open Deep Research (langchain-ai/open_deep_research at 1b7d2e80db9f),
to replay through the rebuild (`harnesses/open-deep-research/1b7d2e8/run.py replay --world …`) for two verdicts:
token-identical (every chat request) and wire-identical by coverage (every recorded request sent once by the copy;
parallel researchers make the cross-thread order the network's: `research/open-deep-research-versions/concurrency.md`).
Not a scored study: answers aren't decrypted, nothing is compared.

**Decisions for the user** (`harnesses/open-deep-research/1b7d2e8/NOTES.md`, "For the user"): clarification off,
the research budgets, search only (no `get_document`), BrowseComp-Plus's server as the world, the question handling,
the downloads. The files take the conservative option of each.

## Setup

| Item | Value |
|---|---|
| Harness | Open Deep Research, commit `1b7d2e80db9faa586165c60e09096dbbfd483a64` (2025-08-10; pyproject 0.0.16; MIT), its frozen `uv.lock` (langgraph 1.2.9, langchain-openai 1.1.14, openai 2.32.0, langchain-mcp-adapters 0.2.1, mcp 1.28.1), started as its evaluation script does (`odr_run.py`: `deep_researcher_builder.compile(MemorySaver())`, `ainvoke`), nothing changed |
| No Harbor | ODR isn't a terminal agent; one Docker container per question (`Dockerfile`, `research/open-deep-research-versions/wrapper.md`) |
| Image | `python:3.11.15-slim-bookworm@sha256:d29f48a3…`, ODR's venv by `uv sync --frozen`; BrowseComp-Plus `046949032b03` in a Python 3.10 venv at its lock's versions (fastmcp 2.9.2, pyserini 1.2.0, torch 2.7.0 CPU, transformers 4.53.2); JDK 21 (`eclipse-temurin:21-jdk-jammy@sha256:d8f38a1b…`); Qwen3-0.6B tokenizer at `c1899de289a0`; tag `mouseion/odr:1b7d2e8-rec1`, built by `record-odr.sh` if missing; its id goes to `image.txt` |
| Model | `kit.glm-5.3-flash` for all four roles (`openai:kit.glm-5.3-flash`), Chat Completions through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1` (`OPENAI_BASE_URL`) |
| Key | `MOUSEION_PROXY_KEY` (else `~/.config/mouseion/proxy-key` on the PC) as `OPENAI_API_KEY`, passed to the container by name |
| Reasoning | none sent: ODR has no effort setting (`init_chat_model(configurable_fields=("model", "max_tokens", "api_key"))`; its `Configuration` has model names and max tokens only), so decision 34's "high everywhere" can't reach ODR's wire without changing ODR; recorded without, as fx was (decision 11). KIT's `reasoning_content` in answers is never sent back |
| Settings | ODR's defaults except: `allow_clarification` false, `search_api` none + `mcp_config` (BrowseComp-Plus's server, tool `search`), `max_concurrent_research_units` 3 (5), `max_researcher_iterations` 3 (6), `max_react_tool_calls` 5 (10); max tokens 10000 / compression 8192 (defaults) |
| World | BrowseComp-Plus's own MCP server, BM25 over its prebuilt Lucene index (HF `Tevatron/browsecomp-plus-indexes` @ `b3f37f70c338`, `bm25/`, 15 files, 2,170,624,147 bytes), k 5, 512-token snippets, search only; in the container on 127.0.0.1:8000 |
| Tasks | 1 smoke (our question) + 10 BrowseComp-Plus questions by query id (`tasks.json`; below) |
| Concurrency, limits | 3 trials at once (`PARALLEL`), 4 CPUs and 8 GB each, 40 minutes per trial (`TRIAL_TIMEOUT`) |
| World log | `<trial>/mouseion-world.jsonl`: start (date as ODR formats it, question, settings, versions), every MCP HTTP exchange (the tap), end (error or final report) |
| Out | `~/mouseion/odr/jobs/<job>/<trial>/` on the PC: `mouseion-world.jsonl`, `final_report.md`, `odr.out`, `mcp.out`, `trial.json` (with the question's sha256); recordings on the homeserver as `recordings/<trial>.jsonl` |

## Tasks

| Task | What |
|---|---|
| **smoke** | our own question about BM25's two parameters (in `tasks.json`); BrowseComp-Plus's corpus can answer it |
| bcp-244, bcp-413, bcp-481, bcp-502, bcp-513, bcp-673, bcp-747, bcp-769, bcp-876, bcp-1089 | BrowseComp-Plus questions (`Tevatron/browsecomp-plus` @ `144cff8e35b5`, test split), ids drawn by `random.Random(20261210).sample` from the 830 ids of `topics-qrels/qrel_golds.txt` |

### The questions

BrowseComp-Plus's questions are stored encrypted (XOR with a key from the BrowseComp canary string), and the canary
asks that they never appear as plain text online. So:

- `record-odr.sh` decrypts the 10 questions **on the PC** with BrowseComp-Plus's own `decrypt_string`
  (`prepare-tasks.py`) into `~/mouseion/odr/questions/`, outside any repository, and copies only their sha256
  hashes into the job (`questions-sha256.json`); the answers aren't decrypted;
- the recordings and world logs contain the questions (every request does): they stay private and are never
  published; the README's Results get the hashes, not the text;
- no question text is committed anywhere in Mouseion.

## How to run (on the PC, only when the user says it's free)

```
mkdir -p ~/mouseion/odr-rec1 && scp <this folder's files> recording-pc:~/mouseion/odr-rec1/
cd ~/mouseion/odr-rec1
ONLY=smoke JOB=odr-1b7d2e8-smoke ./record-odr.sh   # smoke: builds the image, downloads index (2.2 GB) and questions (2.8 GB)
./record-odr.sh                                    # the 10 questions, 3 at a time
```

The first start needs Docker Hub, GitHub, PyPI, PyTorch's index and Hugging Face for the build and the downloads
(about 5 GB of data plus the image, ~4 GB). The script pauses `fast`, keeps Windows awake, and undoes both on exit.
Expected time per trial: 15–40 model requests (at most 60 plus retries) and fast local searches: under 30 minutes
unless KIT is slow (the trial is killed at 40).

**Check before the 10:** the smoke's brief request carries `response_format: json_schema` (strict). If KIT refuses
it, ODR dies at the brief (three tries) and every trial would too: stop and ask the user.

## How to replay

Copy each trial's `mouseion-world.jsonl` next to its recording, then, on the homeserver:

```
.venv/bin/python harnesses/open-deep-research/1b7d2e8/run.py replay recordings/<trial>.jsonl \
    --world <trial>/mouseion-world.jsonl
```

No index, Java or ODR is needed for the replay. A `manifest.json` for `tools/verify.py` comes with the recordings.

## The run

Smoke 2026-12-09 on KIT; main 2026-12-10 00:03–00:21 UTC on OpenRouter through `tools/pilot-chain.sh`: 10
BrowseComp-Plus questions, 103 requests. Six ended with exit 1: ODR's structured-output call hit its 10,000-token
limit with reasoning alone (`LengthFinishReasonError`, world log `end`); ODR sets no reasoning effort, so the
provider's default applied. The recordings hold that crash as it happened.

## Results

11 of 11 recordings token- and wire-identical, the six crashes included (`manifest.json`; `tools/verify.py` 458 of
458, 2026-12-10). The crashes mean six recordings show only ODR's first steps: a finding about ODR with this model,
not about the copy. Seven failed, not six: the other six ended
with an empty report when the supervisor's reply hit the same limit (`finish_reason: length`, no error logged).

**Rerun (2026-12-10, the user):** the seven questions again as job `odr-1b7d2e8-rec1b`, with ODR's own
`research_model_max_tokens` and `final_report_model_max_tokens` at 32,000 (`ODR_*_MAX_TOKENS` in the environment;
ODR has no reasoning-effort setting). Five now end with a report (exit 0); bcp-747 and bcp-876 still don't: the
supervisor's reply used all 32,000 tokens on reasoning, twice. The copy now takes each stage's output limit from the
run's configurable (`run.py` LIMITS; the launched brief and report included). 18 of 18 recordings token- and
wire-identical, the originals included.

## Provider change (2026-12-09, the user)

The smoke went through KIT (`kit.glm-5.3-flash`, proxy port 8788, `recordings/`). The main run goes through
OpenRouter on the user's credits instead of waiting for KIT's daily quota: model `z-ai/glm-5.3-flash` (OpenRouter's
default provider routing), the second recording proxy `mouseion-recorder-or` on port 8789 (`proxy/README.md`),
recordings in `recordings/openrouter/`, named `openrouter/<trial>` in the manifest. The record script's defaults
(`PROXY_PORT` 8789, `MOUSEION_MODEL`) say so; `PILOT_PROVIDER=openrouter tools/pilot-chain.sh run mains` runs it.

Decision 34 said this run's recordings stay local. Through OpenRouter, the BrowseComp-Plus questions and the documents
the copy's search returns reach OpenRouter and its upstream provider; the recordings themselves still stay local.
