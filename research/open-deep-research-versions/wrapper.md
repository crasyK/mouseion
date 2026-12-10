# The run's wrapper (no Harbor)

ODR isn't a terminal agent, so the recording runs it directly, one Docker container per question
(`runs/2026-12-10-open-deep-research-rec1/`):

| Piece | What |
|---|---|
| `Dockerfile` | `python:3.11.15-slim-bookworm` (pinned digest); ODR cloned at 1b7d2e80db9f and `uv sync --frozen` (its own lock); BrowseComp-Plus cloned at 046949032b03 with its server's imports at its lock's versions in a Python 3.10 venv (torch 2.7.0 from PyTorch's CPU index, tevatron at the lock's git revision); JDK 21 from `eclipse-temurin:21-jdk-jammy` (pinned); the Qwen3-0.6B tokenizer at a pinned revision; uv 0.11.29 (pinned) |
| `container-run.sh` | starts `bcp_mcp_server.py` (BM25, streamable HTTP, port 8000) and waits for it, refuses ODR settings in the environment, runs `odr_run.py` |
| `odr_run.py` | ODR's graph as its evaluation script starts it, the run's `configurable`, the world log's start/end lines |
| `bcp_mcp_server.py` | BrowseComp-Plus's server with the tap (`world.md`) |
| `prepare-tasks.py` | PC-side: decrypts the 10 questions into `$DATA/questions` (never committed) |
| `record-odr.sh` | builds the image, downloads the index, prepares the questions, runs the trials through the proxy |

Both processes write one world log (`/out/mouseion-world.jsonl`), each line in one `write` (the tap's lines and the
launcher's two lines can interleave by line only).

The model endpoint is only reachable through the environment: `OPENAI_BASE_URL` (the proxy's per-trial URL) and
`OPENAI_API_KEY` (passed by name). The container has network access (ODR must reach the proxy); the MCP server
listens on 127.0.0.1 inside it.
