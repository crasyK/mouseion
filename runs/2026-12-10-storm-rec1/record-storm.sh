#!/usr/bin/env bash
# Mouseion, STORM 1.1.1 recording run 1: the original STORM (the README's API example, through the launcher that adds
# the world log) writing one article per FreshWiki topic over a local corpus (VectorRM), the smoke plus 10 topics, each
# in its own container, through the homeserver's OpenRouter recording proxy. Runs on recording-pc. The model is
# OpenRouter's, so the gateway's `fast` model keeps running (no pause flag, as Vanna's and PR-Agent's runs); the
# containers are modest (2 CPUs, 5 GB: bge-m3 embeds each query on the CPU). No Harbor: STORM isn't a terminal agent.
#
#   ONLY=smoke JOB=storm-1.1.1-smoke ./record-storm.sh     # the smoke run
#   ./record-storm.sh                                       # the 10 topics, 2 at a time
#
# Sandbox (decision 34, sandbox.sh): each trial's container, where STORM fetches the Wikipedia URLs the model lists,
# is on the internal Docker network mouseion-storm-sbx (no route out, no outside DNS: every fetch fails) with a
# placeholder OPENAI_API_KEY; its base URL http://proxy:8789/r/<id>/v1 is the key forwarder (keyfwd.py, one per job),
# which adds the proxy key (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line)
# and forwards to the recording proxy http://192.0.2.1:8789/r/<id>/v1, nowhere else. check-sandbox.sh proves it
# before the first trial (sandbox-check.txt in the job) and the job stops if it fails; after each trial its folder is
# searched for the key (trial.json: key_in_out).
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), model z-ai/glm-5.3-flash, a random
# PYTHONHASHSEED (STORM's set orders vary per process as they would; the world log keeps the seed and the orders),
# the launcher's settings otherwise (README "The run"). A trial gets 40 minutes (TRIAL_TIMEOUT), then its container
# is killed. Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl, storm.out, results/ (STORM's files), trial.json.
set -euo pipefail

JOB=${JOB:-storm-1.1.1-rec1}
PARALLEL=${PARALLEL:-2}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-2400}
TASKS=(t01 t02 t03 t04 t05 t06 t07 t08 t09 t10)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/storm:1.1.1-rec1}
JOBS="$HOME/mouseion/storm/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
HERE="$(dirname "$(readlink -f "$0")")"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}
# The five roles' max_tokens (the launcher's STORM_MAX_TOKENS). The launcher's default, the example script's limits
# times eight (4000/4000/3200/5600/32000), was the first smoke's: the model spent the whole 4,000 reasoning on 3 of 36
# replies and STORM raised on the empty one. From the second smoke on, 32,000 for every role, as Open Deep Research's
# rerun at 32,000 output tokens (the user, 2026-12-10) (README "The run").
MAX_TOKENS=${STORM_MAX_TOKENS:-32000,32000,32000,32000,32000}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
SBX_HERE="$HERE"
# shellcheck source=sandbox.sh
. "$HERE/sandbox.sh"
FWD="mouseion-storm-fwd-$JOB"

docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -t "$IMAGE" "$HERE"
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

topic_of() {
  python3 -I -c 'import json,sys; print(next(t["topic"] for t in json.load(open(sys.argv[1]))["tasks"] if t["name"] == sys.argv[2]))' \
    "$HERE/tasks.json" "$1"
}

trial() {
  local task=$1 id out start rc keys topic seed
  topic=$(topic_of "$task")
  seed=$(python3 -I -c 'import secrets; print(secrets.randbelow(4294967295) + 1)')
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  chmod 777 "$out"   # the container's user (uid 1000) writes here
  start=$(date -Is)
  echo "$start start $id ($topic, PYTHONHASHSEED $seed)"
  set +e
  local SBX_FLAGS; sbx_flags "$id"
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 2 --memory 5g "${SBX_FLAGS[@]}" -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl -e "MOUSEION_MODEL=$MODEL" \
    -e "PYTHONHASHSEED=$seed" -e "STORM_MAX_TOKENS=$MAX_TOKENS" -v "$out:/out" "$IMAGE" "$topic" > "$out/storm.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","topic","start","end","exit","model","image","network","key_in_out","pythonhashseed","max_tokens"], sys.argv[1:13])), open(sys.argv[13], "w"), indent=1)' \
    "$id" "$task" "$topic" "$start" "$(date -Is)" "$rc" "$MODEL" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$SBX_NET" "$keys" "$seed" "$MAX_TOKENS" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
