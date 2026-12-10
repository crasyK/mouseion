#!/usr/bin/env bash
# Makes "AIDE's Python" for the static check and for replays that rebuild everything (run.py --aide-python):
# Python 3.10 (AIDE's Dockerfile's), aideml 0.2.2 without its dependencies, and the builders' dependencies at the
# versions of the recording image's lock (runs/2026-12-10-aide-rec1/requirements-lock-py310.txt): no torch.
#
#   harnesses/aide/0.2.2/checks/aide-python.sh <dir>      # then: <dir>/bin/python
#
# Needs uv and a network for the downloads; nothing here runs AIDE.
set -euo pipefail
DIR=${1:?usage: aide-python.sh <dir>}
HERE="$(dirname "$(readlink -f "$0")")"
LOCK="$HERE/../../../../runs/2026-12-10-aide-rec1/requirements-lock-py310.txt"
CONS="$(mktemp)"
grep -E '^[A-Za-z0-9_.-]+==' "$LOCK" | sed 's/ \\$//' > "$CONS"
uv venv -q -p 3.10 "$DIR"
VIRTUAL_ENV="$DIR" uv pip install -q -c "$CONS" --index-strategy unsafe-best-match \
  openai httpx black humanize pandas numpy genson funcy backoff jsonschema dataclasses_json omegaconf coolname rich \
  shutup igraph scikit-learn scipy anthropic
VIRTUAL_ENV="$DIR" uv pip install -q --no-deps -c "$CONS" aideml
rm -f "$CONS"
"$DIR/bin/python" -I "$HERE/../world.py" versions
echo
