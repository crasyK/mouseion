#!/usr/bin/env bash
# Mouseion, AIDE ML 0.2.2 recording run 1: the original AIDE (`aide data_dir=… goal=… eval=…`, through the launcher
# that adds the world log) on 10 tasks + a smoke task, each in its own container, through the homeserver's
# recording proxy. Runs on recording-pc, only when the user says the PC is free. Pauses the gateway's `fast` model
# (flag file) and keeps Windows awake for the run; undoes both on exit. No Harbor: AIDE isn't a terminal agent.
#
#   ONLY=iris STEPS=2 JOB=aide-0.2.2-smoke ./record-aide.sh    # the smoke run (one draft and its review, twice)
#   ./record-aide.sh                                           # the 10 tasks, 4 at a time
#
# Sandbox (decision 34, sandbox.sh): each trial's container, where AIDE runs the model's scripts, is on the internal
# Docker network mouseion-aide-sbx (no route out, no outside DNS) with a placeholder OPENAI_API_KEY; its base URL
# http://proxy:8788/r/<id>/v1 is the key forwarder (keyfwd.py, one per job), which adds the proxy key
# (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line) and forwards to the
# recording proxy http://192.0.2.1:8788/r/<id>/v1, nowhere else. check-sandbox.sh proves it before the first
# trial (sandbox-check.txt in the job) and the job stops if it fails; after each trial its folder is searched for the
# key (trial.json: key_in_out).
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), model kit.glm-5.3-flash for code and review, AIDE's other settings at their
# defaults except agent.steps (STEPS, 8), exec.timeout=300 (a script gets 5 minutes; the default hour would let one
# run take hours) and generate_report=False (with report.model at its default, gpt-4.1, AIDE would send the report to
# api.openai.com itself; research/aide-versions/side-calls.md). A trial gets 45 minutes (TRIAL_TIMEOUT), then its
# container is killed. Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl, aide.out, logs/ (journal.json, best
# solution), workspaces/, trial.json.
set -euo pipefail

JOB=${JOB:-aide-0.2.2-rec1}
STEPS=${STEPS:-8}
PARALLEL=${PARALLEL:-4}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-2700}
TASKS=(house_prices bitcoin_price wine breast_cancer digits diabetes linnerud friedman1 imbalanced hastie)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="iris" for the smoke run
IMAGE=${IMAGE:-mouseion/aide:0.2.2-rec1}
JOBS="$HOME/mouseion/aide/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
# The key goes only to the forwarder (-e MOUSEION_PROXY_KEY, by name); the trials get a placeholder.
SBX_HERE="$HERE"
# shellcheck source=sandbox.sh
. "$HERE/sandbox.sh"
FWD="mouseion-aide-fwd-$JOB"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /tasks/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"

sbx_network
KEEP=
cleanup() {
  rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  docker ps -aq --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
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

sbx_forwarder "$FWD" "$IMAGE" "mouseion.job=$JOB"
for _ in $(seq 1 20); do docker logs "$FWD" 2>&1 | grep -q "^keyfwd: " && break; sleep 1; done
if ! "$HERE/check-sandbox.sh" "$IMAGE" > "$JOBS/$JOB/sandbox-check.txt" 2>&1; then
  cat "$JOBS/$JOB/sandbox-check.txt" >&2; echo "sandbox check failed: no trial started" >&2; exit 5
fi
cat "$JOBS/$JOB/sandbox-check.txt"

field() {  # field <task> <goal|eval>: the task's text from tasks.json
  python3 -I -c 'import json,sys; print(next(t[sys.argv[2]] for t in json.load(open(sys.argv[3])) if t["name"] == sys.argv[1]))' \
    "$1" "$2" "$HERE/tasks.json"
}

trial() {
  local task=$1 id out goal eval_ start rc keys
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  chmod 777 "$out"   # the container's user (uid 1000) writes here
  goal=$(field "$task" goal)
  eval_=$(field "$task" eval)
  start=$(date -Is)
  echo "$start start $id"
  set +e
  local SBX_FLAGS; sbx_flags "$id"
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 4 --memory 8g "${SBX_FLAGS[@]}" -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl \
    -v "$out:/out" "$IMAGE" \
    "data_dir=/tasks/$task/data" "goal=$goal" "eval=$eval_" \
    "agent.code.model=$MODEL" "agent.feedback.model=$MODEL" "agent.steps=$STEPS" \
    exec.timeout=300 generate_report=False log_dir=/out/logs workspace_dir=/out/workspaces \
    > "$out/aide.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","steps","image","network","key_in_out"], sys.argv[1:10])), open(sys.argv[10], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$STEPS" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$SBX_NET" "$keys" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | grep -vc "^$KEEP\$")" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/<id>.jsonl"
