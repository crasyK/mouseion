#!/usr/bin/env bash
# The side Python run.py uses for side.py (BrowserGym's serialization and AgentLab's parse): Python 3.12 with
# beautifulsoup4, soupsieve, lxml, pyparsing and typing-extensions at the recording image's versions, hash-checked
# (side-requirements.txt, cut from runs/2026-12-10-agentlab-rec1/requirements-lock-py312.txt).
#   checks/side-python.sh [<dir>]        (default: data/side next to run.py, where run.py finds it)
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
DIR=${1:-"$HERE/../data/side"}
uv venv -q --clear -p 3.12 "$DIR"
VIRTUAL_ENV="$DIR" uv pip install -q --require-hashes --no-deps -r "$HERE/side-requirements.txt"
"$DIR/bin/python" -I "$HERE/../side.py" versions; echo
