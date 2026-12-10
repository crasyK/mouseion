#!/usr/bin/env bash
# One trial inside the image: BrowseComp-Plus's BM25 search behind GPT-Researcher's custom-retriever contract
# (bcp_retriever_server.py, the tap writing the world log) on 127.0.0.1:8000, then GPT-Researcher on one question
# (gptr_run.py), both writing /out/mouseion-world.jsonl.
#   container-run.sh <question file>        (record-gptr.sh mounts /index, /questions and /out)
# The model endpoint and key come from the environment by name (OPENAI_BASE_URL, OPENAI_API_KEY: the sandbox's
# forwarder and a placeholder).
set -euo pipefail
q=${1:?usage: container-run.sh <question file>}
world=/out/mouseion-world.jsonl
/opt/bcp-venv/bin/python -I /opt/mouseion/bcp_retriever_server.py --bcp /opt/bcp --log "$world" --port 8000 -- \
  --index-path /index/bm25 > /out/retriever.out 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true' EXIT
for _ in $(seq 600); do   # the index and the JVM load in well under a minute; 5 minutes at most
  grep -q "retriever on" /out/retriever.out 2>/dev/null && break
  kill -0 $server 2>/dev/null || { echo "the retriever died" >&2; tail -20 /out/retriever.out >&2; exit 4; }
  sleep 0.5
done
grep -q "retriever on" /out/retriever.out || { echo "the retriever didn't start" >&2; exit 4; }
# GPT-Researcher reads its settings from the environment over its defaults: none but gptr_run.py's may be set.
for v in RETRIEVER RETRIEVER_ENDPOINT FAST_LLM SMART_LLM STRATEGIC_LLM EMBEDDING CONTEXT_FILTER TYPESAFE_API_KEY \
         LLM_KWARGS CONFIG_PATH REPORT_SOURCE MAX_CONTENT_CHARS COMPRESSION_THRESHOLD KEYWORD_RELATIVE_THRESHOLD \
         KEYWORD_MAX_RESULTS SIMILARITY_THRESHOLD SMART_TOKEN_LIMIT FAST_TOKEN_LIMIT STRATEGIC_TOKEN_LIMIT \
         MAX_ITERATIONS TOTAL_WORDS REPORT_FORMAT LANGUAGE TEMPERATURE CURATE_SOURCES PROMPT_FAMILY \
         MAX_SEARCH_RESULTS_PER_QUERY LLM_PROVIDER FAST_LLM_MODEL SMART_LLM_MODEL EMBEDDING_PROVIDER \
         IMAGE_GENERATION_ENABLED MCP_STRATEGY AGENT_ROLE; do
  [ -z "${!v:-}" ] || { echo "$v is set in the environment: GPT-Researcher would use it over the run's settings" >&2; exit 5; }
done
cd /home/runner   # GPT-Researcher may write logs or outputs under the working directory; nothing is kept from it
/opt/gptr-venv/bin/python -I /opt/mouseion/gptr_run.py --question-file "$q" --world "$world" \
  --report /out/report.md
