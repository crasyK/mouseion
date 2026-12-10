#!/usr/bin/env bash
# Makes "Vanna's Python" for the static check (checks/first_check.py): Python 3.12 with vanna[openai] 2.0.2 and every
# dependency at the recording image's lock (runs/2026-12-10-vanna-rec1/requirements-lock-py312.txt), hash-checked.
#
#   harnesses/vanna/2.0.2/checks/vanna-python.sh <dir>      # then: <dir>/bin/python
#
# Needs uv and a network for the downloads; nothing here runs Vanna.
set -euo pipefail
DIR=${1:?usage: vanna-python.sh <dir>}
HERE="$(dirname "$(readlink -f "$0")")"
LOCK="$HERE/../../../../runs/2026-12-10-vanna-rec1/requirements-lock-py312.txt"
uv venv -q -p 3.12 "$DIR"
VIRTUAL_ENV="$DIR" uv pip install -q --require-hashes -r "$LOCK"
"$DIR/bin/python" -I -c 'import vanna, openai, pandas, pydantic; print("vanna", vanna.__file__, "openai", openai.__version__, "pandas", pandas.__version__, "pydantic", pydantic.__version__)'
