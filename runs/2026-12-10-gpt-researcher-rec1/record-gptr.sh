#!/usr/bin/env bash
# Mouseion, GPT-Researcher 3.8.0 recording run 1: the original GPT-Researcher (gptr_run.py, its README's PIP usage,
# research_report) with BrowseComp-Plus's BM25 search beside it as its custom retriever, one container per question,
# through the homeserver's OpenRouter recording proxy. Runs on recording-pc. GPT-Researcher is light (three model
# requests per question, local searches; no GPU): it leaves the gateway's `fast` model and the pause flag alone (other
# jobs on the PC own them).
#
#   ONLY=smoke JOB=gptr-3.8.0-smoke ./record-gptr.sh     # the smoke run (our own question)
#   ./record-gptr.sh                                     # the 10 BrowseComp-Plus questions, 2 at a time
#
# The world's data is Open Deep Research's (the same BrowseComp-Plus index and the same ten questions): $DATA defaults
# to ~/mouseion/odr, where record-odr.sh downloaded the index and decrypted the questions. Each step below is skipped
# when done, so a fresh PC gets them the same way (the index 2.17 GB, the dataset about 2.8 GB). The questions stay
# on the PC and in the recordings: never commit or publish them (README, "The questions").
#
# Sandbox (decision 34's pattern, sandbox.sh, as PR-Agent's): each trial's container is on the internal Docker network
# mouseion-gptr-sbx (no route out, no outside DNS) with a placeholder OPENAI_API_KEY; its base URL
# http://proxy:8789/r/<id>/v1 is the key forwarder (keyfwd.py, one per job), which adds the proxy key
# (MOUSEION_PROXY_KEY, else the key file; through the environment, never on a command line) and forwards to the
# recording proxy http://192.0.2.1:8789/r/<id>/v1, nowhere else. check-sandbox.sh proves it before the first
# trial (sandbox-check.txt in the job); after each trial its folder is searched for the key (trial.json: key_in_out).
# Each trial: a recording id `<task>__<7 random characters>`; model z-ai/glm-5.3-flash for every role (gptr_run.py).
# A trial gets 30 minutes (TRIAL_TIMEOUT). Out: $JOBS/$JOB/<id>/ with mouseion-world.jsonl, report.md, trial.out,
# retriever.out, trial.json (with the question's sha256).
set -euo pipefail

JOB=${JOB:-gptr-3.8.0-rec1}
PARALLEL=${PARALLEL:-2}
TRIAL_TIMEOUT=${TRIAL_TIMEOUT:-1800}
TASKS=(bcp-244 bcp-413 bcp-481 bcp-502 bcp-513 bcp-673 bcp-747 bcp-769 bcp-876 bcp-1089)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="smoke" for the smoke run
IMAGE=${IMAGE:-mouseion/gptr:3.8.0-rec1}
DATA=${DATA:-$HOME/mouseion/odr}
JOBS="$HOME/mouseion/gptr/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
HERE="$(dirname "$(readlink -f "$0")")"

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi
SBX_HERE="$HERE"
# shellcheck source=sandbox.sh
. "$HERE/sandbox.sh"
FWD="mouseion-gptr-fwd-$JOB"

docker build -q -t "$IMAGE" "$HERE" >/dev/null   # cached layers; rebuilt when a launcher changes
mkdir -p "$JOBS/$JOB" "$DATA/index" "$DATA/hf" "$DATA/questions"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/mouseion/tasks.json > "$JOBS/$JOB/tasks.json"
cmp "$JOBS/$JOB/tasks.json" "$HERE/tasks.json"

# The index: BrowseComp-Plus's prebuilt BM25 Lucene index at the pinned revision, checked by file count and bytes
# (record-odr.sh's step; skipped when Open Deep Research's run already made it).
if [ ! -f "$DATA/index/.done" ]; then
  docker run --rm --user "$(id -u)" -e HF_HUB_OFFLINE=0 -e HF_HOME=/hf -v "$DATA/hf:/hf" -v "$DATA/index:/dl" \
    --entrypoint /opt/bcp-venv/bin/python "$IMAGE" -I -c '
import json, os
from huggingface_hub import snapshot_download
s = json.load(open("/opt/mouseion/tasks.json"))["index"]
snapshot_download(s["dataset"], repo_type="dataset", revision=s["revision"], allow_patterns=[s["include"]], local_dir="/dl")
files = [os.path.join(d, f) for d, _, fs in os.walk("/dl/bm25") for f in fs]
n, b = len(files), sum(os.path.getsize(f) for f in files)
assert (n, b) == (s["files"], s["bytes"]), (n, b)
print(f"index: {n} files, {b} bytes")'
  touch "$DATA/index/.done"
fi
# The questions (prepare-tasks.py, BrowseComp-Plus's own decrypt_string; the text is never printed).
if [ ! -f "$DATA/questions/sha256.json" ]; then
  docker run --rm --user "$(id -u)" -e HF_HUB_OFFLINE=0 -e HF_DATASETS_OFFLINE=0 -e HF_HOME=/hf \
    -v "$DATA/hf:/hf" -v "$DATA/questions:/q" -v "$HERE/prepare-tasks.py:/opt/mouseion/prepare-tasks.py:ro" \
    --entrypoint /opt/bcp-venv/bin/python "$IMAGE" -I /opt/mouseion/prepare-tasks.py /opt/bcp \
    /opt/mouseion/tasks.json /q
fi
cp "$DATA/questions/sha256.json" "$JOBS/$JOB/questions-sha256.json"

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
    --cpus 2 --memory 6g "${SBX_FLAGS[@]}" \
    -v "$DATA/index:/index:ro" -v "$DATA/questions:/questions:ro" -v "$out:/out" "$IMAGE" \
    "/questions/$task.txt" > "$out/trial.out" 2>&1
  rc=$?
  set -e
  docker rm -f "$id" >/dev/null 2>&1 || true
  keys=$(set +o pipefail; grep -r -a -c -F -f <(printf '%s\n' "$MOUSEION_PROXY_KEY") "$out" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}')
  python3 -I -c 'import json,sys; json.dump(dict(zip(["id","task","start","end","exit","image","network","key_in_out","question_sha256"], sys.argv[1:10])), open(sys.argv[10], "w"), indent=1)' \
    "$id" "$task" "$start" "$(date -Is)" "$rc" "$(cut -d' ' -f1 "$JOBS/$JOB/image.txt")" "$SBX_NET" "$keys" \
    "$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$DATA/questions/sha256.json" "$task")" \
    "$out/trial.json"
  echo "$(date -Is) end $id (exit $rc)"
}

for t in "${TASKS[@]}"; do
  while [ "$(jobs -rp | wc -l)" -ge "$PARALLEL" ]; do wait -n || true; done
  trial "$t" &
done
wait
echo "all trials finished at $(date -Is); recordings on the homeserver: recordings/openrouter/<id>.jsonl"
