# Sourced by record-dbgpt.sh and check-sandbox.sh: DB-GPT's sandbox (decision 34, as AIDE's and Vanna's sandbox.sh).
# DB-GPT runs the SQL the model writes (its SQLite connector, on the trial's copy of the database) and the Python the
# model writes (code_interpreter: a subprocess of the webserver), so the trial container (webserver and all) is
# on an internal Docker network (no gateway, no route out, no outside DNS) with a placeholder key. Its only neighbour
# is the key forwarder (keyfwd.py, alias `proxy`), which holds the proxy key and forwards to the recording proxy and
# nowhere else.
SBX_NET=${SBX_NET:-mouseion-dbgpt-sbx}
SBX_PLACEHOLDER_KEY=mouseion-sandbox-no-key        # the OpenAI client refuses an empty key
SBX_BASE="http://proxy:8789/r/__TRIAL__/v1"         # the forwarder; it sends to http://192.0.2.1:8789/r/...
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

# The flags every sandboxed container gets (trials and the check alike); no proxy key among them.
sbx_flags() {  # sbx_flags <trial id>
  SBX_FLAGS=(--network "$SBX_NET" --dns 0.0.0.0 -e "OPENAI_API_KEY=$SBX_PLACEHOLDER_KEY" -e "OPENAI_BASE_URL=${SBX_BASE/__TRIAL__/$1}")
}
