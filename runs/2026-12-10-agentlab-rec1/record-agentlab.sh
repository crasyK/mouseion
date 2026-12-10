#!/usr/bin/env bash
# Mouseion, AgentLab 0.4.2 recording run 1: AgentLab's GenericAgent (run_task.py: what a Study runs for one
# experiment, AGENT_4o's flags, the model through AgentLab's self-hosted "vllm" backend) on BrowserGym's MiniWoB++
# tasks, in a container per trial, through the homeserver's OpenRouter recording proxy. Runs on recording-pc. Pauses the
# gateway's `fast` model (flag file) and keeps Windows awake for the run; undoes both on exit. No Harbor.
#
#   ONLY=smoke JOB=agentlab-0.4.2-smoke ./record-agentlab.sh     # the smoke run (miniwob.click-test)
#   ./record-agentlab.sh                                         # the 10 tasks, 4 at a time
#   CHECK_URL=http://127.0.0.1:<port>/r/__TRIAL__/v1 ONLY=… JOB=… ./record-agentlab.sh
#                                         # the static check: a local test recorder in front of a scripted stub
#                                         # (--network host, no proxy key; checks/pc_check.sh)
#
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), VLLM_API_URL
# http://192.0.2.1:8789/r/<id>/v1, the proxy key as VLLM_API_KEY (MOUSEION_PROXY_KEY, else the key file;
# through the environment, never on a command line), model z-ai/glm-5.3-flash, AgentLab's settings as run_task.py
# says (GenericAgent has no reasoning-effort setting: none is sent). A trial gets 30 minutes (TRIAL_TIMEOUT), then its
# container is killed. Out: $JOBS/$JOB/<id>/ with world.jsonl, result.json, exp/, connects.jsonl (should not
# exist), agentlab.out, trial.json.
set -euo pipefail

JOB=${JOB:-agentlab-0.4.2-rec1}
PARALLEL=${PARALLEL:-4}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1800}
TASKS=(click-button click-link enter-text click-checkboxes choose-list login-user click-tab-2 use-autocomplete
       navigate-tree email-inbox)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/agentlab:0.4.2-rec1}
JOBS="$HOME/mouseion/agentlab/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"
BASE=${CHECK_URL:-"http://192.0.2.1:${PROXY_PORT:-8789}/r/__TRIAL__/v1"}
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}
NET=()

if [ -n "${CHECK_URL:-}" ]; then
  export VLLM_API_KEY=${CHECK_KEY:?CHECK_KEY: the test recorder\'s dummy key}
  NET=(--network host)
else
  if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
    [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
    export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
  fi
  # AgentLab's vllm backend reads VLLM_API_KEY; each container gets it by name (-e VLLM_API_KEY).
  export VLLM_API_KEY="$MOUSEION_PROXY_KEY"
fi

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/browser-version.txt > "$JOBS/$JOB/browser-version.txt"

KEEP=
MINE=   # the pause flag is removed only by the run that made it (other entries' runs may share the PC)
cleanup() {
  [ -n "$MINE" ] && rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  docker ps -q --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
  echo "cleanup done: pause flag $([ -n "$MINE" ] && echo removed || echo "left (not ours)"), containers gone (keep-awake ends within 30 s)"
}
trap cleanup EXIT

if [ -z "${CHECK_URL:-}" ]; then
  [ -e "$FLAG" ] || { touch "$FLAG"; MINE=1; }
  "$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/keepawake.ps1")" < /dev/null &
  KEEP=$!
  for _ in $(seq 1 30); do
    (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null || break
    sleep 5
  done
  if (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null; then echo "fast did not stop" >&2; exit 3; fi
  echo "fast paused at $(date -Is)"
fi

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
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" "${NET[@]}" \
    --cpus 2 --memory 4g --shm-size 1g \
    -e VLLM_API_KEY -e "VLLM_API_URL=${BASE/__TRIAL__/$id}" -e "MOUSEION_MODEL=$MODEL" \
    -v "$out:/out" "$IMAGE" "$task" \
    > "$out/agentlab.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","model","image"], sys.argv[1:8])), open(sys.argv[8], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$MODEL" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | grep -vc "^${KEEP:-x}\$")" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | grep -vc "^${KEEP:-x}\$")" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
