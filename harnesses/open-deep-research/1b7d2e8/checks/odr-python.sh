#!/usr/bin/env bash
# Makes "ODR's Python" for the static check: Open Deep Research's own frozen lock (uv.lock at 1b7d2e80db9f) in a
# Python 3.11 venv (langgraph.json's python_version), the project itself not installed (the checks put src/ on
# sys.path). The recording image (runs/2026-12-10-open-deep-research-rec1/Dockerfile) installs the same lock.
#
#   harnesses/open-deep-research/1b7d2e8/checks/odr-python.sh <ODR checkout at 1b7d2e80db9f> <venv dir>
#   # then: <venv dir>/bin/python
#
# Needs uv and a network for the downloads; nothing here runs ODR.
set -euo pipefail
ODR=$(readlink -f "${1:?usage: odr-python.sh <odr checkout> <venv dir>}")
DIR=$(readlink -f "${2:?usage: odr-python.sh <odr checkout> <venv dir>}")
test "$(git -C "$ODR" rev-parse HEAD)" = 1b7d2e80db9faa586165c60e09096dbbfd483a64 || {
  echo "the checkout isn't at 1b7d2e80db9f" >&2; exit 1; }
(cd "$ODR" && UV_PROJECT_ENVIRONMENT="$DIR" uv sync -q --frozen --no-install-project --python 3.11)
"$DIR/bin/python" -I -c "import importlib.metadata as m; print(' '.join(f'{p} {m.version(p)}' for p in
  ('langgraph', 'langchain-core', 'langchain-openai', 'openai', 'httpx', 'langchain-mcp-adapters', 'mcp')))"
