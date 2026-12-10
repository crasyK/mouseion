# R&D-Agent 1.0.0: research

Specialized round 3 (decision 39): the research-lab entry. R&D-Agent (Microsoft) automates a data-science R&D loop:
it **proposes** (problems, hypotheses, a task sketch), **implements** (CoSTEER writes `main.py` and evolves it against
an evaluator), **runs** it in a code environment and **feeds back** on the result, keeping a trace of experiments and
a knowledge base of what worked. This entry rebuilds the data-science scenario (`rdagent data_science`) on local
datasets, the way AIDE's entry does.

| | |
|---|---|
| Source | github.com/microsoft/RD-Agent, tag `v1.0.0` |
| Release used | PyPI `rdagent` 1.0.0, uploaded 2026-09-23 11:07 UTC: sdist `rdagent-1.0.0.tar.gz` sha256 `06d41c135a290079f5c1002aae2b82cc24342e1ccc8a10561f10c513dd665570`, wheel sha256 `8b92797b282910e14831fff8f48f3b67032c4d9aca349e3e90f82ccbfebc0e52`. Latest on PyPI on 2026-12-10 (checked). |
| Licence | MIT, Copyright (c) Microsoft Corporation |
| Model access | `rdagent.oai.backend.LiteLLMAPIBackend` (the default backend) over `litellm.completion` / `litellm.embedding`, `OPENAI_API_BASE` = the proxy (the survey's "LiteLLM `OPENAI_API_BASE` + embeddings") |
| Python | 3.11 (`python:3.11-slim`, digest in the Dockerfile); the README asks for 3.10 or 3.11 |
| Dependencies | resolved with the sdist's `constraints/3.11.txt`, `--exclude-newer 2026-09-24`: litellm 1.102.1, openai 2.54.0, httpx 0.28.1, pydantic 2.13.5, jinja2 3.1.6, pandas 3.0.6, numpy 2.2.6, scipy 1.14.1 (`runs/2026-12-10-rd-agent-rec1/requirements-lock-py311.txt`, hashed). The code environment: pandas, numpy, scipy, scikit-learn 1.9.1, lightgbm, coverage 7.16.1 (`kenv-lock-py311.txt`) |
| Driver | `runs/2026-12-10-rd-agent-rec1/mouseion_rd-agent.py`: `rdagent data_science --competition <task> --loop-n <n>` (the CLI itself) plus observers that log the world; no request is touched |

## Files

| File | What |
|---|---|
| `loop.md` | the loop's steps and every model call in them: templates, targets, retries, what each prompt is made of |
| `request-assembly.md`, `example-request-1.0.0.json`, `example-embedding-request-1.0.0.json`, `example-headers-1.0.0.json` | the chat and embedding bodies, parameters, headers, resends, streaming |
| `world.md` | the tasks, the code environment and sandbox, what the world log holds and why |

Tools: R&D-Agent's data-science loop calls none (no function calling: every reply is text, JSON or a Python code
block). Compaction: none; long stdout is shortened by `shrink_text` and, past a token bound, by a model call that
the recordings never reached (`loop.md`). Memory: within one run, the trace and CoSTEER's knowledge base (with
embeddings); none across runs (no knowledge base path set).

## How it was studied

The installed 1.0.0 package was read (`app/data_science/loop.py`, `scenarios/data_science/{loop,scen,proposal,dev}`,
`components/coder/{CoSTEER,data_science/pipeline}`, `components/knowledge_management`, `oai/backend/{base,litellm}.py`,
`utils/{env,agent,workflow,fmt}`, `core/{proposal,experiment,evolving_framework}.py`). Then R&D-Agent itself was run
in process against a scripted stub with sockets blocked (`harnesses/rd-agent/1.0.0/checks/`): two loops on iris, once
answered well and once with an HTTP 500, a non-JSON reply (the JSON hint), a validation failure, a reply cut at the
length limit, failing code and an evaluator reply missing a field. Every claim in `loop.md` and
`request-assembly.md` was checked against those bytes and the recordings.

## Settings the recording run uses

R&D-Agent's defaults except: the chat model `openai/z-ai/glm-5.3-flash`, reasoning effort `high`, the embedding
model `openai/openai/text-embedding-3-small` (OpenRouter serves both), the custom-data scenario
(`DS_SCEN=…DataScienceScen`, `DS_LOCAL_DATA_PATH=/tasks`), the code environment `conda` (a venv behind a stand-in, no
Docker-in-Docker), `DS_CODER_MAX_LOOP=3` (default 10) and `DS_RUNNER_MAX_LOOP=1` (default 3), `--loop-n 2`, and
`LITELLM_LOCAL_MODEL_COST_MAP=True` (LiteLLM would fetch its price list from GitHub). Notable defaults kept:
`coder_on_whole_pipeline` (one `main.py`, no component coders), one trace, no planner, no idea pool, no critique
or rewrite of hypotheses, `sample_data_by_LLM` (a `--debug` run first), temperature 0.5, streaming, no `max_tokens`.
