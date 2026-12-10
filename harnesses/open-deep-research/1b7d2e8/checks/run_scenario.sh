#!/usr/bin/env bash
# One scenario through ODR's own graph, offline: the stand-in BrowseComp-Plus MCP server (its own code, a stub
# corpus) on a loopback port, then checks/odr_side.py in ODR's Python. Writes <out>/{recording,requests,world}.jsonl.
#   run_scenario.sh <odr python> <odr checkout> <bcp python> <bcp checkout> <qwen3 tokenizer dir> <corpus.json> \
#                   <scenario> <out dir> <port>
set -euo pipefail
odr_py=$1 odr=$2 bcp_py=$3 bcp=$4 tok=$5 corpus=$6 scenario=$7 out=$8 port=$9
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
run_dir=$(cd -- "$here/../../../../runs/2026-12-10-open-deep-research-rec1" && pwd)
mkdir -p "$out"
rm -f "$out/world.jsonl" "$out/recording.jsonl" "$out/requests.jsonl"
MOUSEION_QWEN3_TOKENIZER=$tok "$bcp_py" -I "$run_dir/bcp_mcp_server.py" --bcp "$bcp" --log "$out/world.jsonl" \
  --stub-corpus "$corpus" -- --searcher-type bm25 --index-path /none --transport streamable-http --port "$port" \
  > "$out/server.out" 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true' EXIT
for _ in $(seq 60); do
  grep -q "Uvicorn running" "$out/server.out" 2>/dev/null && break
  sleep 0.5
done
"$odr_py" -I "$here/odr_side.py" --odr "$odr" --run-dir "$run_dir" --scenario "$scenario" --out "$out" \
  --mcp-port "$port" --world "$out/world.jsonl"
