#!/usr/bin/env bash
# Mouseion, little-coder 1.20.0 recording run 1 (decision 35, specialized round 2, batch 1): little-coder's own
# Terminal-Bench 2.0 adapter (benchmarks/harbor_adapter, through mouseion_little_coder.py) on the coding rounds'
# Terminal-Bench 2.1 tasks, through the homeserver's OpenRouter recording proxy (port 8789). Runs on recording-pc.
#
#   ONLY="fix-git" JOB=little-coder-1.20.0-smoke ./record-little-coder.sh    # the smoke
#   ./record-little-coder.sh                                                   # the 10 tasks
#
# Not done here, unlike the coding rounds' scripts: pausing `fast` and the keep-awake that goes with its pause flag.
# Other agents record on the PC at the same time (round 2 runs three entries at once); the flag is theirs to set and
# remove, and a second script removing it on exit would undo their pause. Two trials at a time keep this modest.
set -euo pipefail

JOB=${JOB:-little-coder-1.20.0-rec1}
TASKS=(fix-git cobol-modernization overfull-hbox regex-log log-summary-date-ranges sqlite-db-truncate
       nginx-request-logging openssl-selfsigned-cert polyglot-c-py constraints-scheduling)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"
N=${N:-2}
HERE="$(dirname "$(readlink -f "$0")")"
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
IMAGE=${MOUSEION_LC_IMAGE:-mouseion/little-coder:1.20.0-rec1}
LC_SRC=${MOUSEION_LC_SRC:-$HOME/mouseion/little-coder/src}
LC_SHA256=3efafdd9e84ab01f7f1f075de8787d1eba5a187d5c9e9e06da910481e64d6bdf   # GitHub's tarball of tag v1.20.0
PROXY_URL="http://192.0.2.1:8789/r/__TRIAL__/v1"
MODEL=${MOUSEION_MODEL:-llamacpp/z-ai/glm-5.3-flash}

if [ -z "${MOUSEION_PROXY_KEY:-}" ]; then
  [ -r "$KEYFILE" ] || { echo "no MOUSEION_PROXY_KEY and no proxy key at $KEYFILE" >&2; exit 2; }
  export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
fi

# The adapter's Python (benchmarks/harbor_adapter, benchmarks/rpc_client.py) comes from the same tarball as the image.
if [ ! -f "$LC_SRC/benchmarks/harbor_adapter/little_coder_agent.py" ]; then
  mkdir -p "$LC_SRC"
  curl -fsSL -o /tmp/lc-$$.tgz "https://api.github.com/repos/itayinbarr/little-coder/tarball/v1.20.0"
  echo "$LC_SHA256  /tmp/lc-$$.tgz" | sha256sum -c -
  tar -xzf /tmp/lc-$$.tgz -C "$LC_SRC" --strip-components=1 && rm /tmp/lc-$$.tgz
fi

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" "$HERE"
fi
mkdir -p "$JOBS/$JOB-image"
docker image inspect "$IMAGE" --format '{{.Id}} {{json .RepoDigests}}' > "$JOBS/$JOB-image/image.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/fs-list.txt > "$JOBS/$JOB-image/fs-list.txt"
docker run --rm --entrypoint cat "$IMAGE" /opt/install.txt > "$JOBS/$JOB-image/install.txt"
# The proxy answers from inside a container on this machine (the controller's network).
docker run --rm --entrypoint node "$IMAGE" -e 'fetch("http://192.0.2.1:8789/").then(r=>console.log("proxy reachable: HTTP",r.status)).catch(e=>{console.error("proxy unreachable:",e.message);process.exit(1)})'

TASK_ARGS=()
for t in "${TASKS[@]}"; do TASK_ARGS+=(-i "$t"); done
cleanup() { docker ps -aq --filter "label=mouseion.trial" --filter "name=mouseion-lc-" | xargs -r docker rm -f >/dev/null 2>&1 || true; }
trap cleanup EXIT

cd "$HOME/mouseion/tb"
echo "harbor starts at $(date -Is): $JOB, ${#TASKS[@]} task(s), $N at a time"
PYTHONPATH="$HERE:$LC_SRC" MOUSEION_LC_SRC="$LC_SRC" MOUSEION_LC_IMAGE="$IMAGE" "$HOME/.local/bin/harbor" run \
  -a mouseion_little_coder:MouseionLittleCoder -m "$MODEL" --ak "proxy_url=$PROXY_URL" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n "$N" --agent-timeout-multiplier 3 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
