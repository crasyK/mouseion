# Vanna 2.0.2: research

Batch 2 of specialized round 2 (decision 35, `docs/specialized-round2.md`), data / SQL. The rebuild is
`harnesses/vanna/2.0.2/`, the recording run `runs/2026-12-10-vanna-rec1/`.

## Sources and version

| Item | Value |
|---|---|
| Package | PyPI `vanna` 2.0.2 (2026-02-02, still the latest on 2026-12-10), wheel `vanna-2.0.2-py3-none-any.whl`, sha256 `d54f039572b0bcc520859ba99b7a587bdf96eebafc0c77c28fe44c0962550553`; sdist sha256 `39ca66d7c7033dfd864c4cd3477fee0b8962921410e999f8669f7d527bca942e` |
| Repository | github.com/vanna-ai/vanna, tag `v2.0.2`, commit `365d0617c1a4567ffee1b19b40c27feb4206bfcf` ("Bump version from 2.0.1 to 2.0.2"); dormant since (the survey's "dormant") |
| Licence | MIT, "Copyright (c) 2024 Vanna.AI" (the wheel's metadata, the repository's LICENSE). The copy quotes its prompt, tool descriptions and texts under it (`harnesses/vanna/2.0.2/NOTES.md`) |
| How it is meant to run | the quickstart notebook `notebooks/quickstart.ipynb` at the tag (linked from vanna.ai/docs/quick-start): `ToolRegistry` with `RunSqlTool(SqliteRunner)`, `VisualizeDataTool`, `SaveQuestionToolArgsTool` (admin only), `SearchSavedCorrectToolUsesTool`; `DemoAgentMemory(max_items=1000)`; a cookie-based `SimpleUserResolver` (admin@example.com → group admin); `AgentConfig()`; served by `VannaFastAPIServer`. The notebook's LLM is `AnthropicLlmService`; the survey's endpoint is `OpenAILlmService(model, api_key, base_url)` (Chat Completions) |
| Dependencies (the recording image) | `uv pip compile vanna[openai]==2.0.2 --python-version 3.12 --exclude-newer 2026-02-03`: openai 2.16.0, httpx 0.28.1, pandas 3.0.0, numpy 2.4.2, pydantic 2.12.5, plotly 6.5.2, 33 packages (`runs/2026-12-10-vanna-rec1/requirements-lock-py312.txt`) |
| Harbor | none: Vanna is a library with a web server, not a terminal agent (`wrapper.md`) |

Vanna 2.0 is a rewrite of 0.x (the old `VannaBase` with `train()`/`ask()` lives on under `vanna/legacy/`). 2.0's agent
is a plain tool loop; the "retrieval before SQL" of the survey is the memory tool the system prompt orders the model to
call first, not code that runs before the request (`memory.md`).

## Files

| File | What |
|---|---|
| `prompt-assembly.md`, `system-prompt-2.0.2.txt` | the system prompt: DefaultSystemPromptBuilder, the date, the memory section; the context enhancer that never adds anything here |
| `tools-2.0.2.json` | the four tools as sent (registration order; pydantic 2.12.5's model_json_schema) |
| `request-assembly.md`, `example-request-2.0.2.json` | body, key order, streaming, the stream reader, how history and arguments go back, reasoning (never), retries |
| `tool-results.md` | every tool's texts: the CSV, the cut, the file names, errors, the argument check, the memory search |
| `memory.md` | DemoAgentMemory and what lives across questions; no compaction, no side calls |
| `world.md` | the world (BIRD dev on SQLite), where the raw answers are cut, the launcher, the sandbox |

## How the research was done

From the wheel, offline. The original's own builders (prompt, tools, request) and its whole loop ran only in the
static check: the recording run's launcher with Vanna in a venv made from the lock, against Mouseion's KIT stub behind
a test recorder on 127.0.0.1 (`harnesses/vanna/2.0.2/checks/`). A first probe ran the loop with an httpx
`MockTransport` and `socket.connect` refused.
