#!/usr/bin/env bash
# Nod 0.10.11, recording run 1: each errand (a scenario of Nod's own capability evals) in its own Nod, one at a time.
#
#   ./record-nod.sh                       # every errand in errands.txt, real model through the recording proxy
#   ONLY=latest-email JOB=nod-0.10.11-smoke ./record-nod.sh
#   MODE=mock JOB=nod-mock ./record-nod.sh   # the static drive: the mock model (driver/mock_model.mjs), no endpoint
#
# On recording-pc in ~/mouseion/nod-rec1 (this folder's files, plus Nod's source in ./nod at tag nod-v0.10.11 with its
# `pnpm install --frozen-lockfile`). The proxy key is read from ~/.config/mouseion/proxy-key into the forwarder's
# environment only (never on a command line, never in Nod's containers).
#
# Sandbox (decision 34): Nod's server, its workspace container (every command the model runs) and its browser are on
# the internal Docker network $SBX_NET (no route out, no outside DNS) with a placeholder model key. The only other
# members are PostgreSQL and the forwarder (driver/keyfwd.mjs, alias `proxy`), which is also on the default bridge and
# forwards to the recording proxy and nowhere else. Nod's server starts its workspace and browser containers through
# the PC's Docker socket (mounted into the server container; Nod's own code, not the model's, uses it).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
MODE=${MODE:-real}
NODSRC=${NODSRC:-$HERE/nod}
JOBS=${JOBS:-$HERE/jobs}
JOB=${JOB:-nod-0.10.11-$(date -u +%Y%m%d-%H%M%S)}
SBX_NET=${SBX_NET:-mouseion-nod-sbx}
PROXY_HOST=${PROXY_HOST:-192.0.2.1}
PROXY_PORT=${PROXY_PORT:-8789}
MODEL=${MOUSEION_MODEL:-z-ai/glm-5.3-flash}
SERVER_IMAGE=mouseion/nod-server:0.10.11
WORKSPACE_IMAGE=mouseion/nod-workspace:0.10.11
BROWSER_IMAGE=mouseion/nod-browser:0.10.11
PG_IMAGE=postgres:17-alpine@sha256:eee6c6e1b0894fa4fe0075eb054af9fd1cf39a35321c2d4110626cfe506411fb
ERRAND_TIMEOUT=${ERRAND_TIMEOUT:-1800}
mkdir -p "$JOBS/$JOB"
OUT=$JOBS/$JOB

docker network inspect "$SBX_NET" >/dev/null 2>&1 || docker network create --internal "$SBX_NET" >/dev/null
[ "$(docker network inspect "$SBX_NET" --format '{{.Internal}}')" = true ] || { echo "$SBX_NET is not internal" >&2; exit 1; }

# PostgreSQL for the errands (one schema each, dropped after the export).
PG=mouseion-nod-pg
if ! docker ps --format '{{.Names}}' | grep -qx $PG; then
  docker rm -f $PG >/dev/null 2>&1 || true
  docker run -d --name $PG --network "$SBX_NET" --network-alias postgres -e POSTGRES_USER=nod -e POSTGRES_PASSWORD=nod-rec1 \
    -e POSTGRES_DB=nod --tmpfs /var/lib/postgresql/data "$PG_IMAGE" >/dev/null
  until docker exec $PG pg_isready -U nod >/dev/null 2>&1; do sleep 1; done
  sleep 2
fi

# The forwarder (real) or the mock model (mock), alias `proxy` on the internal network.
FWD=mouseion-nod-proxy
docker rm -f $FWD >/dev/null 2>&1 || true
if [ "$MODE" = mock ]; then
  docker run -d --name $FWD --network "$SBX_NET" --network-alias proxy -u "$(id -u):$(id -g)" -v "$HERE/driver:$HERE/driver:ro" \
    -v "$OUT:$OUT" "$SERVER_IMAGE" node "$HERE/driver/mock_model.mjs" --listen 0.0.0.0:8789 --out "$OUT/recordings" \
    --models "$HERE/driver/mock-models.json" ${MOCK_SCRIPT:+--script "$MOCK_SCRIPT"} >/dev/null
else
  MOUSEION_PROXY_KEY=$(cat ~/.config/mouseion/proxy-key) docker run -d --name $FWD --network bridge -e MOUSEION_PROXY_KEY \
    -v "$HERE/driver:$HERE/driver:ro" "$SERVER_IMAGE" node "$HERE/driver/keyfwd.mjs" --listen 0.0.0.0:8789 \
    --upstream "$PROXY_HOST:$PROXY_PORT" >/dev/null
  docker network connect --alias proxy "$SBX_NET" $FWD
fi

{ echo "job $JOB mode $MODE model $MODEL"; git -C "$NODSRC" log -1 --format='nod %H %cd'
  for i in $SERVER_IMAGE $WORKSPACE_IMAGE $BROWSER_IMAGE $PG_IMAGE; do echo "$i $(docker image inspect "$i" --format '{{.Id}}')"; done
} > "$OUT/versions.txt"

DOCKER_GID=$(stat -c %g /var/run/docker.sock)
ERRANDS=${ONLY:-$(grep -v '^#' "$HERE/errands.txt" | awk '{print $1}')}
for errand in $ERRANDS; do
  trial="nod-${errand}__$(head -c 6 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 7)"
  dir=$OUT/$trial
  mkdir -p "$dir"
  echo "$(date -u +%FT%TZ) start $trial"
  start=$(date +%s)
  set +e
  timeout "$ERRAND_TIMEOUT" docker run --rm --name "nod-rec-$trial" --network "$SBX_NET" --dns 0.0.0.0 \
    -u "$(id -u):$(id -g)" --group-add "$DOCKER_GID" -v /var/run/docker.sock:/var/run/docker.sock \
    -v "$NODSRC:$NODSRC" -v "$HERE/driver:$HERE/driver:ro" -v "$OUT:$OUT" -w "$NODSRC" -e HOME=/tmp -e NOD="$NODSRC" \
    -e PG_URL=postgresql://nod:nod-rec1@postgres:5432/nod -e SBX_NET="$SBX_NET" \
    -e NOD_WORKSPACE_IMAGE=$WORKSPACE_IMAGE -e NOD_BROWSER_IMAGE=$BROWSER_IMAGE \
    -e LLM_PROVIDER=compatible -e LLM_MODEL="$MODEL" -e OPENAI_COMPATIBLE_BASE_URL="http://proxy:8789/r/$trial/v1" \
    -e OPENAI_COMPATIBLE_API_KEY=mouseion-sandbox-no-key -e NOD_ANALYTICS_ENABLED=false \
    --memory 4g --cpus 2 "$SERVER_IMAGE" node --import tsx "$HERE/driver/run_errand.mts" "$errand" "$dir" > "$dir/run.out" 2>&1
  code=$?
  set -e
  docker ps -a --format '{{.Names}}' | grep -E "^nod-(workspace|browser)-" | xargs -r docker rm -f >/dev/null 2>&1 || true
  printf '{"id":"%s","errand":"%s","start":%s,"end":%s,"exit":%s,"mode":"%s"}\n' "$trial" "$errand" "$start" "$(date +%s)" "$code" "$MODE" > "$dir/trial.json"
  key_hits=0
  if [ "$MODE" = real ]; then key_hits=$(grep -r -c -F -f ~/.config/mouseion/proxy-key "$dir" 2>/dev/null | awk -F: '{s+=$NF} END {print s+0}' || true); fi
  echo "$(date -u +%FT%TZ) end $trial exit $code key_in_out $key_hits"
done
docker logs $FWD > "$OUT/proxy.log" 2>&1 || true
