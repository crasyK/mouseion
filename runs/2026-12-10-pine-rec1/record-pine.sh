#!/usr/bin/env bash
# Mouseion, pine 0.85.0 recording run 1: pine's daemon (`pine start`) woken by events from local sources, one
# scenario per container (scenarios/*.json, run by image/run_scenario.mjs), its one model the homeserver's recording
# proxy. Runs on recording-pc, only when the user says the PC is free. Pauses the gateway's `fast` model (flag file) and
# keeps Windows awake for the run; undoes both on exit. No Harbor: pine isn't a terminal agent.
#
#   ONLY=00-smoke JOB=pine-0.85.0-smoke ./record-pine.sh     # the smoke run
#   ./record-pine.sh                                          # the other 12 scenarios, one after another
#
# Each scenario: a recording id `pine-<scenario>__<7 random characters>`, base URL
# http://192.0.2.1:8788/r/<id>/v1 (pine's models.json `kit` server), the proxy key as MOUSEION_PROXY_KEY (else the
# key file; through the environment, never on a command line; pine writes it to its .env inside the container), model
# kit.glm-5.3-flash, thinking high. One scenario at a time (PARALLEL is 1 and stays 1): pine also asks the proxy's root
# for /props (llama.cpp slots) before its requests, which the proxy records apart from any trial; one at a time, those
# probes belong to the scenario running then. A scenario gets 30 minutes (TRIAL_TIMEOUT), then its container is
# killed. Out: $JOBS/$JOB/<id>/ with world.json, decider.jsonl, steps.jsonl, pine.log, connects.jsonl,
# files-end/, run.out, trial.json; recordings on the homeserver: recordings/<id>.jsonl.
set -euo pipefail

JOB=${JOB:-pine-0.85.0-rec1}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1800}
SCENARIOS=(01-schedule-start 02-folder 03-folder-debounce 04-throttle 05-webhook-source 06-route-call 07-route-ask
           08-route-wake-untrusted 09-route-wake-owner 10-goal 11-feed 12-owner-chat)
[ -n "${ONLY:-}" ] && read -r -a SCENARIOS <<< "$ONLY"   # ONLY="00-smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/pine:0.85.0-rec1}
JOBS="$HOME/mouseion/pine/jobs"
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

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -f "$HERE/image/Dockerfile" -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint node "$IMAGE" -e 'const fs=require("fs"); for (const p of ["@pmndre/pine","@earendil-works/pi-coding-agent","openai","undici"]) console.log(p, JSON.parse(fs.readFileSync("/opt/mouseion/node_modules/" + p + "/package.json")).version)' \
  > "$JOBS/$JOB/versions.txt"
grep -qx '@pmndre/pine 0.85.0' "$JOBS/$JOB/versions.txt" || { echo "the image's pine is not 0.85.0" >&2; exit 4; }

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

for s in "${SCENARIOS[@]}"; do
  [ -r "$HERE/scenarios/$s.json" ] || { echo "no scenario $s" >&2; exit 2; }
  id="pine-${s}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  mkdir -p "$out"
  start=$(date -Is)
  echo "$start start $id"
  set +e
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 2 --memory 4g \
    -e MOUSEION_PROXY_KEY -e "PINE_BASE_URL=${BASE/__TRIAL__/$id}" -e "PINE_MODEL=$MODEL" \
    -e "SCENARIO_TIMEOUT=$((TRIAL_TIMEOUT - 120))" \
    -v "$out:/out" "$IMAGE" "/opt/mouseion/scenarios/$s.json" \
    > "$out/run.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","scenario","start","end","exit","image"], sys.argv[1:7])), open(sys.argv[7], "w"), indent=1)' \
    "$id" "$s" "$start" "$(date -Is)" "$rc" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
done
echo "all scenarios finished at $(date -Is); recordings on the homeserver: recordings/<id>.jsonl"
