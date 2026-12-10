#!/usr/bin/env bash
# One trial inside the image: BrowseComp-Plus's MCP server (BM25, its own code, the tap writing the world log) on
# 127.0.0.1:8000, then Open Deep Research on one question (odr_run.py), both writing /out/mouseion-world.jsonl.
#   container-run.sh <question file>        (record-odr.sh mounts /index, /questions and /out)
# The model endpoint and key come from the environment by name (OPENAI_BASE_URL, OPENAI_API_KEY).
set -euo pipefail
q=${1:?usage: container-run.sh <question file>}
world=/out/mouseion-world.jsonl
/opt/bcp-venv/bin/python -I /opt/mouseion/bcp_mcp_server.py --bcp /opt/bcp --log "$world" -- \
  --searcher-type bm25 --index-path /index/bm25 --transport streamable-http --port 8000 > /out/mcp.out 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true' EXIT
for _ in $(seq 600); do   # the index and the JVM load in well under a minute; 5 minutes at most
  grep -q "Uvicorn running" /out/mcp.out 2>/dev/null && break
  kill -0 $server 2>/dev/null || { echo "the MCP server died" >&2; tail -20 /out/mcp.out >&2; exit 4; }
  sleep 0.5
done
grep -q "Uvicorn running" /out/mcp.out || { echo "the MCP server didn't start" >&2; exit 4; }
# ODR reads its settings from the environment before its configurable (Configuration.from_runnable_config): none of
# its field names may be set here.
for v in MAX_CONCURRENT_RESEARCH_UNITS MAX_RESEARCHER_ITERATIONS MAX_REACT_TOOL_CALLS ALLOW_CLARIFICATION \
         SEARCH_API MCP_CONFIG MCP_PROMPT RESEARCH_MODEL COMPRESSION_MODEL FINAL_REPORT_MODEL SUMMARIZATION_MODEL \
         MAX_STRUCTURED_OUTPUT_RETRIES RESEARCH_MODEL_MAX_TOKENS COMPRESSION_MODEL_MAX_TOKENS \
         FINAL_REPORT_MODEL_MAX_TOKENS SUMMARIZATION_MODEL_MAX_TOKENS MAX_CONTENT_LENGTH; do
  [ -z "${!v:-}" ] || { echo "$v is set in the environment: ODR would use it over the run's settings" >&2; exit 5; }
done
[ -z "${GET_API_KEYS_FROM_CONFIG:-}" ] || { echo "GET_API_KEYS_FROM_CONFIG is set" >&2; exit 5; }
/opt/odr/.venv/bin/python -I /opt/mouseion/odr_run.py --question-file "$q" --world "$world" \
  --report /out/final_report.md
