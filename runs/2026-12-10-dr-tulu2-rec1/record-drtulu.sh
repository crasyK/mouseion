#!/usr/bin/env bash
# Mouseion, DR Tulu 2 (allenai/dr-tulu2 9ef5fd0) recording run 1: the original evaluation client (drtulu2.eval.generate,
# through drtulu_run.py, which swaps in Verifiers' Chat Completions client and writes the world log's start line)
# against DR Tulu's own search-and-terminal service over BrowseComp-Plus, one question per trial, through the
# homeserver's OpenRouter recording proxy. Runs on recording-pc. The model is OpenRouter's, so the gateway's `fast`
# model keeps running; containers are small (service 2 CPUs / 6 GB, client 1 CPU / 2 GB).
#
#   ONLY=smoke JOB=drtulu2-9ef5fd0-smoke ./record-drtulu.sh   # the smoke run
#   ./record-drtulu.sh                                         # the 10 BrowseComp-Plus questions, 3 at a time
#
# Needs on the PC: the image (built from DR Tulu's unchanged drtulu2-client/Dockerfile at 9ef5fd0, README.md), the
# corpus in DR Tulu's form (prepare-corpus.py, $DT/corpus), BrowseComp-Plus's BM25 index and the decrypted questions
# of Open Deep Research's run ($ODR/index/bm25, $ODR/questions/<task>.txt).
#
# Sandbox (decision 34, sandbox.sh): each trial gets its own internal Docker network (no route out, no outside DNS)
# with the service (alias `svc`, which runs the model's shell pipelines) and the client (placeholder VLLM_API_KEY,
# --model-url http://proxy:8789/r/<id>; generate.py appends /v1). The key forwarder (keyfwd.py, one per job) joins
# each trial's network as `proxy`, adds the proxy key (MOUSEION_PROXY_KEY, else the key file; through the environment,
# never on a command line) and forwards to the recording proxy and nowhere else. check-sandbox.sh proves it before the
# first trial (sandbox-check.txt in the job); after each trial its folder is searched for the key (trial.json).
# Each trial: a recording id `<task>__<7 random characters>` (Harbor's form), model z-ai/glm-5.3-flash, DR Tulu's
# BrowseComp-Plus config with max_tool_calls 20 (drtulu_run.py; the config's 150 is out of the budget). A trial gets
# 40 minutes (TRIAL_TIMEOUT), then its containers are killed. Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl (the
# launcher's start and end lines, the asset store's uuid4 draws), world-svc.jsonl (the service's HTTP exchanges),
# world.jsonl (both, by time: the replay's world log), client.out, svc.out, run/ (generate.py's output), trial.json.
set -euo pipefail

JOB=${JOB:-drtulu2-9ef5fd0-rec1}
PARALLEL=${PARALLEL:-3}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-2400}
TASKS=(bcp-244 bcp-413 bcp-481 bcp-502 bcp-513 bcp-673 bcp-747 bcp-769 bcp-876 bcp-1089)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/drtulu2:9ef5fd0}
DT="$HOME/mouseion/drtulu"
ODR="$HOME/mouseion/odr"
JOBS="$DT/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
HERE="$(dirname "$(readlink -f "$0")")"
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}
MAX_TOOL_CALLS=${MAX_TOOL_CALLS:-20}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
SBX_HERE="$HERE"
# shellcheck source=sandbox.sh
. "$HERE/sandbox.sh"
FWD="mouseion-drtulu-fwd-$JOB"

docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "no image $IMAGE (README.md: how it was built)" >&2; exit 4; }
[ -f "$DT/corpus/corpus.sqlite" ] || { echo "no corpus at $DT/corpus (prepare-corpus.py)" >&2; exit 4; }
[ -d "$ODR/index/bm25" ] || { echo "no BM25 index at $ODR/index/bm25" >&2; exit 4; }
for t in "${TASKS[@]}"; do [ -f "$ODR/questions/$t.txt" ] || { echo "no question $t" >&2; exit 4; }; done
mkdir -p "$JOBS/$JOB"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"

sbx_network "$SBX_NET"
cleanup() {
  docker ps -aq --filter "label=mouseion.job=$JOB" | xargs -r docker rm -f >/dev/null
  docker network ls -q --filter "label=mouseion.job=$JOB" | xargs -r docker network rm >/dev/null
  echo "cleanup done: the job's containers and networks are gone"
}
trap cleanup EXIT

sbx_forwarder "$FWD" "$IMAGE" "mouseion.job=$JOB"
sbx_join "$FWD" "$SBX_NET"
for _ in $(seq 1 20); do docker logs "$FWD" 2>&1 | grep -q "^keyfwd: " && break; sleep 1; done
if ! "$HERE/check-sandbox.sh" "$IMAGE" > "$JOBS/$JOB/sandbox-check.txt" 2>&1; then
  cat "$JOBS/$JOB/sandbox-check.txt" >&2; echo "sandbox check failed: no trial started" >&2; exit 5
fi
cat "$JOBS/$JOB/sandbox-check.txt"

trial() {
  local task=$1 k=$2 id out net svc start rc keys
  id="${task}__$(set +o pipefail; tr -dc 'A-Za-z0-9' < /dev/urandom 2>/dev/null | head -c 7)"
  out="$JOBS/$JOB/$id"
  net="$SBX_NET-$JOB-$k"
  svc="$id-svc"
  mkdir -p "$out"
  chmod 777 "$out"   # the containers' user (uid 10001) writes here
  start=$(date -Is)
  echo "$start start $id"
  sbx_network "$net" "mouseion.job=$JOB"
  sbx_join "$FWD" "$net"
  local SBX_FLAGS SBX_ENV SBX_MODEL_URL; sbx_flags "$net"; sbx_client_env "$id"
  set +e
  docker run -d --name "$svc" --label "mouseion.job=$JOB" --cpus 2 --memory 6g "${SBX_FLAGS[@]}" --network-alias svc \
    -v "$DT/corpus:/corpus:ro" -v "$ODR/index/bm25:/index:ro" -v "$HERE/mouseion_tap.py:/opt/mouseion/mouseion_tap.py:ro" \
    -v "$out:/out" -e DRTULU2_CORPUS=/corpus/corpus.sqlite -e DRTULU2_INDEX=/index -e PYTHONPATH=/opt/mouseion \
    -e MOUSEION_SVC_LOG=/out/world-svc.jsonl \
    "$IMAGE" uvicorn mouseion_tap:create_app --factory --host 0.0.0.0 --port 8000 >/dev/null
  for _ in $(seq 1 120); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$svc" 2>/dev/null)" = healthy ] && break; sleep 2
  done
  timeout --kill-after=30 "$TRIAL_TIMEOUT" docker run --rm --name "$id" --label "mouseion.job=$JOB" \
    --cpus 1 --memory 2g "${SBX_FLAGS[@]}" "${SBX_ENV[@]}" --user 10001 -e HOME=/tmp -e PYTHONPATH=/opt/mouseion \
    -e MOUSEION_WORLD_LOG=/out/mouseion-world.jsonl \
    -v "$HERE/drtulu_run.py:/opt/mouseion/drtulu_run.py:ro" -v "$HERE/sitecustomize.py:/opt/mouseion/sitecustomize.py:ro" \
    -v "$ODR/questions/$task.txt:/questions/$task.txt:ro" -v "$out:/out" \
    --entrypoint /opt/eval/bin/python "$IMAGE" /opt/mouseion/drtulu_run.py --id "$task" \
    --question-file "/questions/$task.txt" --model "$MODEL" --model-url "$SBX_MODEL_URL" --search-url http://svc:8000 \
    --max-tool-calls "$MAX_TOOL_CALLS" > "$out/client.out" 2>&1
  rc=$?
  docker logs "$svc" > "$out/svc.out" 2>&1
  docker rm -f "$id" "$svc" >/dev/null 2>&1
  docker network disconnect "$net" "$FWD" >/dev/null 2>&1
  docker network rm "$net" >/dev/null 2>&1
  set -e
  python3 -I -c 'import json,sys
o=sys.argv[1]; es=[]
for f in ("mouseion-world.jsonl","world-svc.jsonl"):
    try: es+=[json.loads(x) for x in open(f"{o}/{f}",encoding="utf-8") if x.strip()]
    except FileNotFoundError: pass
es.sort(key=lambda e:e["ts"])
open(f"{o}/world.jsonl","w",encoding="utf-8").write("".join(json.dumps(e,ensure_ascii=False)+"\n" for e in es))' "$out"
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","model","max_tool_calls","image","network","key_in_out"], sys.argv[1:11])), open(sys.argv[11], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$MODEL" "$MAX_TOOL_CALLS" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$net" "$keys" "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

k=0
for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  k=$((k + 1))
  trial "$t" "$k" &
done
while [ "$(jobs -rp | wc -l)" -gt 0 ]; do wait -n || true; done
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
