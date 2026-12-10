#!/usr/bin/env bash
# Mouseion, DB-GPT 0.8.3 recording run 1: the original DB-GPT webserver (its openai profile install, through the
# launcher that adds the world log and asks as the web UI asks) on the 11 BIRD dev tasks + smoke of Vanna's run, each
# in its own container, through the homeserver's OpenRouter recording proxy. Runs on recording-pc. The model is
# OpenRouter's, so the gateway's `fast` model keeps running; containers get 2 CPUs and 4 GB (the webserver with Chroma,
# the code server and the agent). No Harbor: DB-GPT isn't a terminal agent.
#
#   ONLY=smoke JOB=dbgpt-0.8.3-smoke ./record-dbgpt.sh     # the smoke run
#   ./record-dbgpt.sh                                       # the 11 tasks, 4 at a time
#
# Sandbox (decision 34, sandbox.sh): each trial's container, where DB-GPT runs the model's SQL and Python, is on the
# internal Docker network mouseion-dbgpt-sbx (no route out, no outside DNS) with a placeholder OPENAI_API_KEY; its base
# URL http://proxy:8789/r/<id>/v1 is the key forwarder (keyfwd.py, one per job), which adds the proxy key
# (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line) and forwards to the
# recording proxy http://192.0.2.1:8789/r/<id>/v1, nowhere else. check-sandbox.sh proves it before the first
# trial (sandbox-check.txt in the job) and the job stops if it fails; after each trial its folder is searched for the
# key (trial.json: key_in_out).
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), model z-ai/glm-5.3-flash (DB-GPT sends
# the web UI's temperature 0.6 and max_tokens 16384, no reasoning effort: research/dbgpt-versions/request-assembly.md),
# DB-GPT's defaults otherwise. A trial gets 30 minutes (TRIAL_TIMEOUT; the agent's own limit is 900 s per question),
# then its container is killed. Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl, sse-<i>.txt, dbgpt.out, work/,
# trial.json.
set -euo pipefail

JOB=${JOB:-dbgpt-0.8.3-rec1}
PARALLEL=${PARALLEL:-4}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1800}
TASKS=(superhero-simple superhero-moderate student_club-simple student_club-moderate toxicology-simple
       toxicology-moderate california_schools-simple california_schools-moderate formula_1-simple formula_1-moderate
       memory)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/dbgpt:0.8.3-rec1}
JOBS="$HOME/mouseion/dbgpt/jobs"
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
FWD="mouseion-dbgpt-fwd-$JOB"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  [ -f "$HERE/world/tasks.json" ] || { echo "no world/ (make_tasks.py's output) next to the Dockerfile" >&2; exit 4; }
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
    --cpus 2 --memory 4g "${SBX_FLAGS[@]}" -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl -e "MOUSEION_MODEL=$MODEL" \
    -v "$out:/out" "$IMAGE" "$task" > "$out/dbgpt.out" 2>&1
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
