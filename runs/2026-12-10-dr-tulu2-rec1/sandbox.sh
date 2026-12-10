# Sourced by record-drtulu.sh and check-sandbox.sh: DR Tulu 2's sandbox (decision 34, as Vanna's sandbox.sh). DR Tulu's
# search-and-terminal service runs the shell pipelines the model writes (the webterminal tool: rg, grep, head, sed …
# on fetched pages, through its whitelisted pipeline runner), so the service and the client sit on an internal Docker
# network (no gateway, no route out, no outside DNS), one per trial so that every trial's service answers as
# http://svc:8000 (the address shows in the tools' error texts). Neither holds the proxy key; the client's
# VLLM_API_KEY is a placeholder. The one other member is the key forwarder (keyfwd.py, alias `proxy`), which holds the
# proxy key and forwards to the recording proxy and nowhere else.
SBX_NET=${SBX_NET:-mouseion-drtulu-sbx}                # the check's network; trials get $SBX_NET-<n>
SBX_PLACEHOLDER_KEY=mouseion-sandbox-no-key            # the OpenAI client refuses an empty key
SBX_BASE="http://proxy:8789/r/__TRIAL__"               # generate.py appends /v1; the forwarder sends to 192.0.2.1
UPSTREAM=192.0.2.1:${PROXY_PORT:-8789}
SBX_PY=/usr/local/bin/python

sbx_network() {  # sbx_network <name>: an internal network, created if missing
  local net=$1
  docker network inspect "$net" >/dev/null 2>&1 || docker network create --internal --label "${2:-mouseion.sbx=drtulu}" "$net" >/dev/null
  [ "$(docker network inspect "$net" --format '{{.Internal}}')" = true ] || {
    echo "network $net exists but is not internal" >&2; return 1; }
}

sbx_forwarder() {  # sbx_forwarder <name> <image> <label>: start the key forwarder (key by name from the environment)
  local name=$1 image=$2 label=$3
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" --label "$label" --network bridge --restart on-failure:5 --cpus 1 --memory 512m \
    -e MOUSEION_PROXY_KEY -v "$SBX_HERE/keyfwd.py:/opt/mouseion/keyfwd.py:ro" \
    --entrypoint "$SBX_PY" "$image" -I /opt/mouseion/keyfwd.py --listen 0.0.0.0:8789 --upstream "$UPSTREAM" >/dev/null
}

sbx_join() {  # sbx_join <forwarder> <network>: the forwarder answers as `proxy` on that network
  docker network connect --alias proxy "$2" "$1"
}

# The flags of the sandboxed containers (the service, the client, the check); no proxy key among them.
sbx_flags() {  # sbx_flags <network>
  SBX_FLAGS=(--network "$1" --dns 0.0.0.0)
}
sbx_client_env() {  # sbx_client_env <trial id>
  SBX_ENV=(-e "VLLM_API_KEY=$SBX_PLACEHOLDER_KEY")
  SBX_MODEL_URL=${SBX_BASE/__TRIAL__/$1}
}
