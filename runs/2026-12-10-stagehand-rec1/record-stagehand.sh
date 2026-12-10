#!/usr/bin/env bash
# Mouseion, Stagehand 4.5.0 recording run 1: Stagehand v4's act/observe/extract under a fixed script per task
# (driver/run_task.mjs, tasks.json) on a smoke task, 7 MiniWoB++ pages and 3 local pages served inside each trial's
# container, through the homeserver's OpenRouter recording proxy. Runs on recording-pc. The model is OpenRouter's, so
# the gateway's `fast` model keeps running (no pause flag); the pilot chain's jobs are not touched.
#
#   ONLY=smoke JOB=stagehand-4.5.0-smoke ./record-stagehand.sh     # the smoke run
#   ./record-stagehand.sh                                          # the 10 tasks, 3 at a time
#
# Each trial: a recording id `<task>__<7 random characters>`, base URL http://192.0.2.1:8789/r/<id>/v1, the proxy
# key as OPENAI_API_KEY (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line),
# model z-ai/glm-5.3-flash. A trial gets 20 minutes (TRIAL_TIMEOUT), then its container is killed.
# Out: $JOBS/$JOB/<id>/ with world.jsonl, rewards.jsonl, result.json, serve.log, sh.out, trial.json.
set -euo pipefail

JOB=${JOB:-stagehand-4.5.0-rec1}
PARALLEL=${PARALLEL:-3}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1200}
TASKS=(click-button click-link enter-text click-checkboxes choose-list login-user click-tab-2 shop-extract
       recipe-dropdown search-flow)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"
IMAGE=${IMAGE:-mouseion/stagehand:4.5.0-rec1}
JOBS="$HOME/mouseion/stagehand/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
HERE="$(dirname "$(readlink -f "$0")")"
BASE="http://192.0.2.1:${PROXY_PORT:-8789}/r/__TRIAL__/v1"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
export OPENAI_API_KEY="$MOUSEION_PROXY_KEY"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/chromium-version.txt > "$JOBS/$JOB/chromium-version.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/extension-sha256.txt > "$JOBS/$JOB/extension-sha256.txt"

cleanup() {
  docker ps -q --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
  echo "cleanup done: containers gone"
}
trap cleanup EXIT

trial() {
  local task=$1 id out start rc
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  chmod 777 "$out"
  start=$(date -Is)
  echo "$start start $id"
  set +e
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 2 --memory 3g --shm-size 1g \
    -e OPENAI_API_KEY -e "OPENAI_BASE_URL=${BASE/__TRIAL__/$id}" -e "MOUSEION_MODEL=$MODEL" \
    -v "$out:/out" "$IMAGE" "$task" \
    > "$out/sh.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","model","image"], sys.argv[1:8])), open(sys.argv[8], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$MODEL" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
wait
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
