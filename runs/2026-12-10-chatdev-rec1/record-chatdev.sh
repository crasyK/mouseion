#!/usr/bin/env bash
# Mouseion, ChatDev 2.2.0 recording run 1: the original ChatDev (run.py on its ChatDev_v1 workflow, through the
# launcher that adds the world log) on 10 small software tasks + a smoke (tasks.json: ChatDev's own kind of task,
# tiny command-line programs), each in its own container, through the homeserver's OpenRouter recording proxy. Runs on
# recording-pc. The model is OpenRouter's, so the gateway's `fast` model keeps running; the containers are small (1 CPU,
# 2 GB), two at a time. No Harbor: ChatDev isn't a terminal agent.
#
#   ONLY=smoke JOB=chatdev-2.2.0-smoke ./record-chatdev.sh     # the smoke run
#   ./record-chatdev.sh                                         # the 10 tasks, 2 at a time
#
# Sandbox (decision 34, sandbox.sh): each trial's container, where ChatDev's agents run the programs they write (uv
# run, uv add, uv lock: functions/function_calling/uv_related.py), is on the internal Docker network
# mouseion-chatdev-sbx (no route out, no outside DNS) with a placeholder API_KEY; its BASE_URL
# http://proxy:8789/r/<id>/v1 is the key forwarder (keyfwd.py, one per job), which adds the proxy key
# (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line) and forwards to the
# recording proxy http://192.0.2.1:8789/r/<id>/v1, nowhere else. check-sandbox.sh proves it before the first
# trial (sandbox-check.txt in the job) and the job stops if it fails; after each trial its folder is searched for the
# key (trial.json: key_in_out).
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), model z-ai/glm-5.3-flash in all nine
# agent nodes (the launcher writes it where ChatDev_v1.yaml says gpt-4o; ChatDev sends temperature 0.7 and no output
# limit or reasoning setting: research/chatdev-versions/request-assembly.md), ChatDev's defaults otherwise. A trial gets
# 30 minutes (TRIAL_TIMEOUT), then its container is killed. Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl,
# chatdev.out, work/ (ChatDev's WareHouse with the program it wrote, its logs), trial.json.
set -euo pipefail

JOB=${JOB:-chatdev-2.2.0-rec1}
PARALLEL=${PARALLEL:-2}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1800}
TASKS=(bmi password units wordfreq todo caesar primes guess calculator roman)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/chatdev:2.2.0-rec1}
JOBS="$HOME/mouseion/chatdev/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
HERE="$(dirname "$(readlink -f "$0")")"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
SBX_HERE="$HERE"
# shellcheck source=sandbox.sh
. "$HERE/sandbox.sh"
FWD="mouseion-chatdev-fwd-$JOB"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"

sbx_network
cleanup() {
  docker ps -aq --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
  echo "cleanup done: the job's containers are gone"
}
trap cleanup EXIT


sbx_forwarder "$FWD" "$IMAGE" "mouseion.job=$JOB"
for _ in $(seq 1 20); do docker logs "$FWD" 2>&1 | grep -q "^keyfwd: " && break; sleep 1; done
if ! "$HERE/check-sandbox.sh" "$IMAGE" > "$JOBS/$JOB/sandbox-check.txt" 2>&1; then
  cat "$JOBS/$JOB/sandbox-check.txt" >&2; echo "sandbox check failed: no trial started" >&2; exit 5
fi
cat "$JOBS/$JOB/sandbox-check.txt"

trial() {
  local task=$1 id out start rc keys
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  chmod 777 "$out"   # the container's user (uid 1000) writes here
  start=$(date -Is)
  echo "$start start $id"
  set +e
  local SBX_FLAGS; sbx_flags "$id"
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 1 --memory 2g "${SBX_FLAGS[@]}" -e "MOUSEION_MODEL=$MODEL" \
    -v "$out:/out" "$IMAGE" "$task" > "$out/chatdev.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","model","image","network","key_in_out"], sys.argv[1:10])), open(sys.argv[10], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$MODEL" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$SBX_NET" "$keys" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
