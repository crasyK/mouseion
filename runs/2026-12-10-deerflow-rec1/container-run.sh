#!/usr/bin/env bash
# One trial inside the image: BrowseComp-Plus's BM25 search behind SearXNG's JSON API (bcp_searxng_server.py, writing
# the world log) on 127.0.0.1:8088, then DeerFlow's embedded client on one question (deerflow_run.py), both writing
# /out/mouseion-world.jsonl.
#   container-run.sh <question file>        (record-deerflow.sh mounts /index, /questions and /out)
# The model endpoint and key come from the environment by name (OPENAI_BASE_URL, OPENAI_API_KEY: the sandbox's
# forwarder and a placeholder).
set -euo pipefail
q=${1:?usage: container-run.sh <question file>}
world=/out/mouseion-world.jsonl
/opt/bcp-venv/bin/python -I /opt/mouseion/bcp_searxng_server.py --bcp /opt/bcp --log "$world" --port 8088 -- \
  --index-path /index/bm25 > /out/search.out 2>&1 &
server=$!
trap 'kill $server 2>/dev/null || true' EXIT
for _ in $(seq 600); do   # the index and the JVM load in well under a minute; 5 minutes at most
  grep -q "stand-in on" /out/search.out 2>/dev/null && break
  kill -0 $server 2>/dev/null || { echo "the search server died" >&2; tail -20 /out/search.out >&2; exit 4; }
  sleep 0.5
done
grep -q "stand-in on" /out/search.out || { echo "the search server didn't start" >&2; exit 4; }
cd /home/runner
/opt/deer-flow/backend/.venv/bin/python -I /opt/mouseion/deerflow_run.py --question-file "$q" --world "$world" \
  --answer /out/answer.md --config-out /out/config.yaml
