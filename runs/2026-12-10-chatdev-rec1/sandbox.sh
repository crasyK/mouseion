# Sourced by record-chatdev.sh and check-sandbox.sh: ChatDev's sandbox (decision 34, as Vanna's sandbox.sh). ChatDev's
# agents write programs and run them (uv run, uv add, uv lock in the trial's workspace, in ChatDev's own container),
# so the trial container is on an internal Docker network (no gateway, no route out, no outside DNS) with a placeholder
# key. Its only neighbour is the key forwarder (keyfwd.py, alias `proxy`), which holds the proxy key and forwards to the
# recording proxy and nowhere else.
SBX_NET=${SBX_NET:-mouseion-chatdev-sbx}
SBX_PLACEHOLDER_KEY=mouseion-sandbox-no-key        # ChatDev_v1.yaml's ${API_KEY}: the OpenAI client refuses an empty key
SBX_BASE="http://proxy:8789/r/__TRIAL__/v1"         # its ${BASE_URL}: the forwarder, which sends to http://192.0.2.1:8789/r/...
UPSTREAM=192.0.2.1:${PROXY_PORT:-8789}

sbx_network() {  # the internal network, created once
  docker network inspect "$SBX_NET" >/dev/null 2>&1 || docker network create --internal "$SBX_NET" >/dev/null
  [ "$(docker network inspect "$SBX_NET" --format '{{.Internal}}')" = true ] || {
    echo "network $SBX_NET exists but is not internal" >&2; return 1; }
}

sbx_forwarder() {  # sbx_forwarder <name> <image> <label>: start the key forwarder (key by name from the environment)
  local name=$1 image=$2 label=$3
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker run -d --name "$name" --label "$label" --network bridge --restart on-failure:5 \
    -e MOUSEION_PROXY_KEY -v "$SBX_HERE/keyfwd.py:/opt/mouseion/keyfwd.py:ro" \
    --entrypoint python "$image" -I /opt/mouseion/keyfwd.py --listen 0.0.0.0:8789 --upstream "$UPSTREAM" >/dev/null
  docker network connect --alias proxy "$SBX_NET" "$name"
}

# The flags every sandboxed container gets (trials and the check alike); no proxy key among them. uv is offline (no
# index to reach anyway: it fails at once instead of waiting out its retries) and downloads no Python.
sbx_flags() {  # sbx_flags <trial id>
  SBX_FLAGS=(--network "$SBX_NET" --dns 0.0.0.0 -e "API_KEY=$SBX_PLACEHOLDER_KEY" -e "BASE_URL=${SBX_BASE/__TRIAL__/$1}"
             -e UV_OFFLINE=1 -e UV_PYTHON_DOWNLOADS=never)
}
