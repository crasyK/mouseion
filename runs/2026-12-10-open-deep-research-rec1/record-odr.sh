#!/usr/bin/env bash
# Mouseion, Open Deep Research 1b7d2e80db9f recording run 1: the original ODR (odr_run.py, as its own evaluation
# script starts it) with BrowseComp-Plus's own BM25 MCP server beside it, one container per question, through the
# homeserver's recording proxy. Runs on recording-pc, only when the user says the PC is free. Pauses the gateway's
# `fast` model (flag file) and keeps Windows awake for the run; undoes both on exit. No Harbor: ODR isn't a terminal
# agent.
#
#   ONLY=smoke JOB=odr-1b7d2e8-smoke ./record-odr.sh     # the smoke run (our own question)
#   ./record-odr.sh                                      # the 10 BrowseComp-Plus questions, 3 at a time
#
# Before the first trial (each step skipped when done): builds the image; downloads BrowseComp-Plus's BM25 index
# (2.17 GB, Tevatron/browsecomp-plus-indexes at its pinned revision) to $DATA/index; decrypts the 10 questions
# (Tevatron/browsecomp-plus at its pinned revision, about 2.8 GB into $DATA/hf) into $DATA/questions. The questions
# stay on the PC and in the recordings: never commit or publish them (README, "The questions").
#
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), base URL
# http://192.0.2.1:8788/r/<id>/v1, the proxy key as OPENAI_API_KEY (MOUSEION_PROXY_KEY, else the key file;
# through the environment, never on a command line), model kit.glm-5.3-flash for all four roles, ODR's settings as
# odr_run.py's CONFIGURABLE (3 researchers at once, 3 supervisor rounds, 5 tool calls per researcher, no
# clarification). A trial gets 40 minutes (TRIAL_TIMEOUT), then its container is killed. Out: $JOBS/$JOB/<id>/ with
# mouseion-world.jsonl, final_report.md, odr.out, mcp.out, trial.json.
set -euo pipefail

JOB=${JOB:-odr-1b7d2e8-rec1}
PARALLEL=${PARALLEL:-3}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-2400}
TASKS=(bcp-244 bcp-413 bcp-481 bcp-502 bcp-513 bcp-673 bcp-747 bcp-769 bcp-876 bcp-1089)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/odr:1b7d2e8-rec1}
DATA=${DATA:-$HOME/mouseion/odr}
JOBS="$DATA/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"
BASE="http://192.0.2.1:${PROXY_PORT:-8789}/r/__TRIAL__/v1"

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
# The OpenAI SDK reads OPENAI_API_KEY; each container gets it by name (-e OPENAI_API_KEY), never on a command line.
export OPENAI_API_KEY="$MOUSEION_PROXY_KEY"

# Always built (cached layers): odr_run.py changes when the model does (2026-12-09: OpenRouter).
docker build -q -t "$IMAGE" "$HERE" >/dev/null
mkdir -p "$JOBS/$JOB" "$DATA/index" "$DATA/hf" "$DATA/questions"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"

# The index: BrowseComp-Plus's prebuilt BM25 Lucene index (scripts_build_index/download_indexes.sh's first line),
# at the pinned revision; checked by file count and bytes.
if [ ! -f "$DATA/index/.done" ]; then
  docker run --rm --user "$(id -u)" -e HF_HUB_OFFLINE=0 -e HF_HOME=/hf -v "$DATA/hf:/hf" -v "$DATA/index:/dl" \
    --entrypoint /opt/bcp-venv/bin/python "$IMAGE" -I -c '
import json, sys
from huggingface_hub import snapshot_download
s = json.load(open("/opt/mouseion/tasks.json"))["index"]
snapshot_download(s["dataset"], repo_type="dataset", revision=s["revision"], allow_patterns=[s["include"]], local_dir="/dl")
import os
files = [os.path.join(d, f) for d, _, fs in os.walk("/dl/bm25") for f in fs]
n, b = len(files), sum(os.path.getsize(f) for f in files)
assert (n, b) == (s["files"], s["bytes"]), (n, b)
print(f"index: {n} files, {b} bytes")'
  touch "$DATA/index/.done"
fi
# The questions (prepare-tasks.py in the image's BrowseComp-Plus Python; the text is never printed).
if [ ! -f "$DATA/questions/sha256.json" ]; then
  docker run --rm --user "$(id -u)" -e HF_HUB_OFFLINE=0 -e HF_DATASETS_OFFLINE=0 -e HF_HOME=/hf \
    -v "$DATA/hf:/hf" -v "$DATA/questions:/q" -v "$HERE/prepare-tasks.py:/opt/mouseion/prepare-tasks.py:ro" \
    --entrypoint /opt/bcp-venv/bin/python "$IMAGE" -I /opt/mouseion/prepare-tasks.py /opt/bcp \
    /opt/mouseion/tasks.json /q
fi
cp "$DATA/questions/sha256.json" "$JOBS/$JOB/questions-sha256.json"

KEEP=
cleanup() {
  rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  docker ps -q --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
  echo "cleanup done: pause flag removed, containers gone (keep-awake ends within 30 s)"
}
trap cleanup EXIT

touch "$FLAG"
"$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/keepawake.ps1")" < /dev/null &
KEEP=$!
for _ in $(seq 1 30); do
  (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null || break
  sleep 5
done
if (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null; then echo "fast did not stop" >&2; exit 3; fi
echo "fast paused at $(date -Is)"

trial() {
  local task=$1 id out start rc
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  chmod 777 "$out"   # the container's user (uid 1000) writes here
  start=$(date -Is)
  echo "$start start $id"
  set +e
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 4 --memory 8g \
    -e OPENAI_API_KEY -e "OPENAI_BASE_URL=${BASE/__TRIAL__/$id}" \
    -e ODR_RESEARCH_MODEL_MAX_TOKENS -e ODR_FINAL_REPORT_MODEL_MAX_TOKENS \
    -v "$DATA/index:/index:ro" -v "$DATA/questions:/questions:ro" -v "$out:/out" "$IMAGE" \
    "/questions/$task.txt" > "$out/odr.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","image","question_sha256"], sys.argv[1:8])), open(sys.argv[8], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" \
    "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$DATA/questions/sha256.json" "$task")" \
    "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/<id>.jsonl"
