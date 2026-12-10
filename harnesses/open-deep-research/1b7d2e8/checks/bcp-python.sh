#!/usr/bin/env bash
# Makes "BrowseComp-Plus's Python" for the static check: the packages its MCP server imports for the stand-in
# corpus run (fastmcp, transformers and their dependencies; the dense retrievers' and Pyserini's imports stand in,
# bcp_mcp_server.py --stub-corpus) at the versions of BrowseComp-Plus's own uv.lock (046949032b03), Python 3.10.
# The recording image installs the real stack instead (Pyserini, Java 21, torch CPU).
#
#   harnesses/open-deep-research/1b7d2e8/checks/bcp-python.sh <BrowseComp-Plus checkout at 046949032b03> <venv dir>
#
# Needs uv and a network for the downloads.
set -euo pipefail
BCP=$(readlink -f "${1:?usage: bcp-python.sh <bcp checkout> <venv dir>}")
DIR=$(readlink -f "${2:?usage: bcp-python.sh <bcp checkout> <venv dir>}")
test "$(git -C "$BCP" rev-parse HEAD)" = 046949032b0328319cc9a02663a759ec601d9402 || {
  echo "the checkout isn't at 046949032b03" >&2; exit 1; }
CONS=$(mktemp)
trap 'rm -f "$CONS"' EXIT
(cd "$BCP" && uv export -q --frozen --no-hashes --no-emit-project --python 3.10) \
  | grep -E '^[A-Za-z0-9_.-]+==' > "$CONS"
uv venv -q -p 3.10 "$DIR"
VIRTUAL_ENV="$DIR" uv pip install -q -c "$CONS" fastmcp transformers python-dotenv pyngrok anyio starlette
"$DIR/bin/python" -I -c "import importlib.metadata as m; print(' '.join(f'{p} {m.version(p)}' for p in
  ('fastmcp', 'mcp', 'transformers', 'tokenizers', 'pydantic')))"
