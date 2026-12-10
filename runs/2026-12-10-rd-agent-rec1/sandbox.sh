# Sourced by record-rd-agent.sh and check-sandbox.sh: R&D-Agent's sandbox (decision 34; AIDE's, runs/2026-12-10-aide-rec1).
# The trial container (R&D-Agent and every script the model writes: its LocalEnv runs them in a child process of
# the same container) is on an internal Docker network (no gateway, no route out, no outside DNS) with a placeholder
# key. Its only neighbour is the key forwarder (keyfwd.py, alias `proxy`), which holds the proxy key and forwards to
# the recording proxy and nowhere else.
SBX_NET=${SBX_NET:-mouseion-rdagent-sbx}
SBX_PLACEHOLDER_KEY=mouseion-sandbox-no-key        # LiteLLM/OpenAI refuse an empty key
SBX_BASE="http://proxy:8788/r/__TRIAL__/v1"         # the forwarder; it sends to http://192.0.2.1:8789/r/... (OpenRouter recorder)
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
    --entrypoint python "$image" -I /opt/mouseion/keyfwd.py --upstream "$UPSTREAM" >/dev/null
  docker network connect --alias proxy "$SBX_NET" "$name"
}

# The flags every sandboxed container gets (trials and the check alike); no proxy key among them.
sbx_flags() {  # sbx_flags <trial id>
  SBX_FLAGS=(--network "$SBX_NET" --dns 0.0.0.0 -e "OPENAI_API_KEY=$SBX_PLACEHOLDER_KEY" -e "OPENAI_API_BASE=${SBX_BASE/__TRIAL__/$1}")
}
