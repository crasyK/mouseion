#!/usr/bin/env bash
# Makes "GPT-Researcher's Python" for the static check: gpt-researcher 0.17.0 (release v3.8.0) from PyPI with every
# dependency at the recording run's versions (runs/2026-12-10-gpt-researcher-rec1/constraints.txt), CPython 3.12.
#
#   harnesses/gpt-researcher/3.8.0/checks/gptr-python.sh <venv dir>
#
# Needs uv and a network for the downloads. Nothing of GPT-Researcher runs here.
set -euo pipefail
DIR=$(readlink -m "${1:?usage: gptr-python.sh <venv dir>}")
HERE="$(dirname "$(readlink -f "$0")")"
CONS="$HERE/../../../../runs/2026-12-10-gpt-researcher-rec1/constraints.txt"
uv venv -q -p 3.12 "$DIR"
VIRTUAL_ENV="$DIR" uv pip install -q -c "$CONS" gpt-researcher==0.17.0
"$DIR/bin/python" -I -c "import importlib.metadata as m; print(' '.join(f'{p} {m.version(p)}' for p in
  ('gpt-researcher', 'langchain-openai', 'openai', 'langchain-text-splitters', 'json-repair')))"
