#!/usr/bin/env bash
# Mouseion, browser-use 1.0.12 recording run 1: browser-use's own agent (run_task.py: Agent(task,
# llm=ChatOpenAI(model, base_url=…), browser=Browser('chromium', headless=True), use_vision=False).run(max_steps=…))
# on a smoke task and 10 MiniWoB++ pages served inside each trial's container, through the homeserver's recording
# proxy. Runs on recording-pc, only when the user says the PC is free. Pauses the gateway's `fast` model (flag file)
# and keeps Windows awake for the run; undoes both on exit. No Harbor: browser-use isn't a terminal agent.
#
#   ONLY=smoke JOB=browser-use-1.0.12-smoke ./record-browser-use.sh     # the smoke run
#   ./record-browser-use.sh                                             # the 10 tasks, 4 at a time
#
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), base URL
# http://192.0.2.1:8788/r/<id>/v1, the proxy key as OPENAI_API_KEY (MOUSEION_PROXY_KEY, else the key file;
# through the environment, never on a command line), model kit.glm-5.3-flash, max_steps MAX_STEPS (25), browser-use's
# other settings at their defaults (timeout 1700 s, judge on, mode default) and reasoning_effort EFFORT (high by
# decision 34: ChatOpenAI(…, reasoning_effort="high"), browser-use's own setting; EFFORT= sends none). A trial
# gets 40 minutes (TRIAL_TIMEOUT: the run's 1700 s, its delivery turn and the judge), then its
# container is killed. Out: $JOBS/$JOB/<id>/ with world.jsonl, tap/ (exc.jsonl, ipc.jsonl), result.json,
# rewards.jsonl, connects.jsonl (should not exist), workspace/, serve.log, bu.out, trial.json.
set -euo pipefail

JOB=${JOB:-browser-use-1.0.12-rec1}
MAX_STEPS=${MAX_STEPS:-25}
EFFORT=${EFFORT-high}   # decision 34: high, as ChatOpenAI(…, reasoning_effort='high'); EFFORT= sends none
PARALLEL=${PARALLEL:-4}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-2400}
TASKS=(click-button click-link enter-text click-checkboxes choose-list login-user click-tab-2 use-autocomplete
       navigate-tree email-inbox)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/browser-use:1.0.12-rec1}
JOBS="$HOME/mouseion/browser-use/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"
BASE="http://192.0.2.1:${PROXY_PORT:-8789}/r/__TRIAL__/v1"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
# run_task.py reads OPENAI_API_KEY; each container gets it by name (-e OPENAI_API_KEY), never on a command line.
export OPENAI_API_KEY="$MOUSEION_PROXY_KEY"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/chromium-version.txt > "$JOBS/$JOB/chromium-version.txt"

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
  # --shm-size: Chromium's renderer needs more than Docker's 64 MB /dev/shm
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 2 --memory 4g --shm-size 1g \
    -e OPENAI_API_KEY -e "OPENAI_BASE_URL=${BASE/__TRIAL__/$id}" -e "MAX_STEPS=$MAX_STEPS" -e "EFFORT=$EFFORT" \
    -e "MOUSEION_MODEL=$MODEL" \
    -v "$out:/out" "$IMAGE" "$task" \
    > "$out/bu.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","max_steps","effort","image"], sys.argv[1:9])), open(sys.argv[9], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$MAX_STEPS" "$EFFORT" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/<id>.jsonl"
