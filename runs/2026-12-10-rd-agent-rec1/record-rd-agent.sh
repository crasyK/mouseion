#!/usr/bin/env bash
# Mouseion, R&D-Agent 1.0.0 recording run 1: the original R&D-Agent (`rdagent data_science --competition <task>
# --loop-n <n>`, through the launcher that adds the world log) on 10 tasks + a smoke task, each in its own container,
# through the homeserver's OpenRouter recording proxy (8789). Runs on recording-pc. No Harbor: R&D-Agent isn't a
# terminal agent. It doesn't pause the gateway's `fast` model or touch the pilot chain's jobs (both run beside it).
#
#   ONLY=iris JOB=rd-agent-1.0.0-smoke ./record-rd-agent.sh     # the smoke run
#   ./record-rd-agent.sh                                        # the 10 tasks, 3 at a time
#
# Sandbox (decision 34, sandbox.sh, AIDE's): each trial's container, where R&D-Agent runs the model's scripts
# (LocalEnv: a child process in the same container), is on the internal Docker network mouseion-rdagent-sbx (no route
# out, no outside DNS) with a placeholder OPENAI_API_KEY; its OPENAI_API_BASE http://proxy:8788/r/<id>/v1 is the key
# forwarder (keyfwd.py, one per job), which adds the proxy key (MOUSEION_PROXY_KEY, else the key file; through the
# environment, never on a command line) and forwards to http://192.0.2.1:8789/r/<id>/v1, nowhere else.
# check-sandbox.sh proves it before the first trial (sandbox-check.txt in the job) and the job stops if it fails;
# after each trial its folder is searched for the key (trial.json: key_in_out).
#
# Each trial: a recording id `<task>__<7 random characters>`; R&D-Agent's settings at their defaults except
#   CHAT_MODEL=openai/z-ai/glm-5.3-flash, REASONING_EFFORT=high, EMBEDDING_MODEL=openai/openai/text-embedding-3-small
#     (LiteLLM's OpenAI-compatible route to the proxy; OpenRouter serves both models)
#   DS_SCEN=…DataScienceScen (the custom-data scenario: no Kaggle download), DS_LOCAL_DATA_PATH=/tasks
#   DS_CODER_COSTEER_ENV_TYPE=conda (the model's code runs in the container's `kaggle` env, not in Docker-in-Docker)
#   DS_CODER_MAX_LOOP=3 (default 10), DS_RUNNER_MAX_LOOP=1 (default 3): the short loop budget; --loop-n LOOPS (2)
#   LITELLM_LOCAL_MODEL_COST_MAP=True (LiteLLM would fetch its price list from GitHub; no route out)
# A trial gets TRIAL_TIMEOUT (60 minutes), then its container is killed; budget_guard.py on the homeserver stops a
# trial whose recording passes its cap (README). Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl, rdagent.out,
# R&D-Agent's log/ and git_ignore_folder/ (workspaces), trial.json.
set -euo pipefail

JOB=${JOB:-rd-agent-1.0.0-rec1}
LOOPS=${LOOPS:-2}
PARALLEL=${PARALLEL:-3}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-3600}
TASKS=(wine breast_cancer digits diabetes linnerud friedman1 imbalanced hastie moons sparse_regression)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="iris" for the smoke run
IMAGE=${IMAGE:-mouseion/rd-agent:1.0.0-rec1}
JOBS="$HOME/mouseion/rd-agent/jobs"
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
FWD="mouseion-rdagent-fwd-$JOB"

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
  echo "cleanup done: this job's containers gone"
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
    --cpus 3 --memory 6g "${SBX_FLAGS[@]}" -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl \
    -e "CHAT_MODEL=openai/$MODEL" -e REASONING_EFFORT=high -e EMBEDDING_MODEL=openai/openai/text-embedding-3-small \
    -e DS_SCEN=rdagent.scenarios.data_science.scen.DataScienceScen -e DS_LOCAL_DATA_PATH=/tasks \
    -e DS_CODER_COSTEER_ENV_TYPE=conda -e DS_CODER_MAX_LOOP=3 -e DS_RUNNER_MAX_LOOP=1 \
    -e LITELLM_LOCAL_MODEL_COST_MAP=True \
    -v "$out:/out" "$IMAGE" --competition "$task" --loop-n "$LOOPS" \
    > "$out/rdagent.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","loops","image","network","key_in_out"], sys.argv[1:10])), open(sys.argv[10], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$LOOPS" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$SBX_NET" "$keys" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
  sleep 2
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
