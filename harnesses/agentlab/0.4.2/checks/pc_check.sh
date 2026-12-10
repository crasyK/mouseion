#!/usr/bin/env bash
# The static check's real-world part, on the gaming PC: AgentLab's own loop in the recording image
# (runs/2026-12-10-agentlab-rec1/, a real headless Chromium on a real MiniWoB++ page), its model a scripted stub
# (stub_chat.py) behind a test instance of Mouseion's recorder (proxy/recorder.py), all on the PC's loopback, no
# proxy key, no model. Each scenario gives a recording and AgentLab's world log; the homeserver replays them
# (checks/first_check.py).
#
#   pc_check.sh <dir with recorder.py, stub_chat.py, scenarios/*.json, the run folder's files in rec1/> <out dir>
set -euo pipefail
D=$(readlink -f "$1"); OUT=$(readlink -f "$2")
mkdir -p "$OUT"
KEY=mouseion-static-check-key-0123456789
free_port() { python3 -I -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
for sc in "$D"/scenarios/*.json; do
  name=$(basename "$sc" .json)
  run="$OUT/$name"; rm -rf "$run"; mkdir -p "$run/rec" "$run/proxy"
  echo "$KEY" > "$run/proxy/key"; echo "KIT_AI_API_KEY=stub-upstream-key" > "$run/proxy/env"
  ps=$(free_port); pr=$(free_port)
  python3 -I "$D/stub_chat.py" --listen "127.0.0.1:$ps" --script "$sc" --log "$run/stub.jsonl" & stub=$!
  python3 -I "$D/recorder.py" --listen "127.0.0.1:$pr" --upstream "http://127.0.0.1:$ps/v1" \
    --upstream-key-env KIT_AI_API_KEY --env-file "$run/proxy/env" --key-file "$run/proxy/key" --out "$run/rec" \
    2> "$run/proxy/recorder.out" & rec=$!
  sleep 2
  task=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("task","smoke"))' "$sc")
  CHECK_URL="http://127.0.0.1:$pr/r/__TRIAL__/v1" CHECK_KEY=$KEY ONLY=$task JOB="check-$name" PARALLEL=1 \
    TRIAL_TIMEOUT=900 "$D/rec1/record-agentlab.sh" > "$run/record.out" 2>&1 || echo "record-agentlab.sh: exit $?" >> "$run/record.out"
  kill -TERM $rec; sleep 1; kill $stub || true; wait 2>/dev/null || true
  trial=$(ls -d "$HOME/mouseion/agentlab/jobs/check-$name"/*__* | tail -1)
  cp "$trial/world.jsonl" "$run/world.jsonl" 2>/dev/null || true
  cp "$trial/result.json" "$run/result.json" 2>/dev/null || true
  cp "$trial/agentlab.out" "$run/agentlab.out" 2>/dev/null || true
  [ -f "$trial/connects.jsonl" ] && cp "$trial/connects.jsonl" "$run/"
  cp "$run"/rec/*.jsonl "$run/recording.jsonl" 2>/dev/null || true
  echo "$name: $(wc -l < "$run/recording.jsonl" 2>/dev/null || echo 0) recorded, world $(wc -l < "$run/world.jsonl" 2>/dev/null || echo 0) lines"
done
