# GPT-Researcher 3.8.0: the wrapper

GPT-Researcher is a library, not a terminal agent: no Harbor. One Docker container per question
(`runs/2026-12-10-gpt-researcher-rec1/`):

- **Image** (`Dockerfile`): Python 3.12.13; `/opt/gptr-venv` with `gpt-researcher==0.17.0` installed against
  `constraints.txt` (the build fails if the installed set differs); BrowseComp-Plus and its Python 3.10 venv, JDK 21
  and the Qwen3-0.6B tokenizer as in Open Deep Research's image; tiktoken's `o200k_base` cached (GPT-Researcher
  counts tokens for its cost log and would otherwise download it).
- **Trial** (`container-run.sh`): starts the retriever (`bcp_retriever_server.py`, index mounted read-only at
  `/index`), refuses to start if any GPT-Researcher setting is in the environment, then runs `gptr_run.py` on the
  question file. Out: `report.md`, `mouseion-world.jsonl`, `retriever.out`.
- **Launcher** (`gptr_run.py`): `GPTResearcher(query, report_type="research_report")`, `conduct_research()`,
  `write_report()`, as the README's PIP example; settings only through the environment (`RETRIEVER=custom`,
  `RETRIEVER_ENDPOINT`, the three LLMs). Writes the world log's `start` and `end` lines.
- **Sandbox** (`sandbox.sh`, `keyfwd.py`, `check-sandbox.sh`, PR-Agent's pattern): the container sits on the internal
  network `mouseion-gptr-sbx` with a placeholder `OPENAI_API_KEY`; its `OPENAI_BASE_URL` is a key forwarder that adds
  the proxy key and forwards only to the recording proxy (`192.0.2.1:8789`). The check proves no other route
  and no key inside before the first trial; each trial's output is searched for the key afterwards.
- **Driver** (`record-gptr.sh`): builds the image if needed, reuses Open Deep Research's index and decrypted
  questions on the PC (`~/mouseion/odr`), 2 trials at once, 2 CPUs and 6 GB each, 30 minutes per trial.

GPT-Researcher runs no model-written code; the model's output only becomes search queries and the report.
