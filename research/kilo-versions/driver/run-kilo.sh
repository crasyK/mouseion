#!/usr/bin/env bash
# run-kilo.sh <scenario.json> <outdir> [provider id] [kilo run flags...]   (env: KILO_REPO, MODELS_JSON, RG_DIR)
# Runs Kilo CLI 7.8.32's own `kilo run` from source, offline (preload.ts), with the config our wrapper would write.
set -uo pipefail
SC=$(readlink -f "$1"); OUT=$(readlink -m "$2"); PROV=${3:-kit}; shift 3 || true
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=${KILO_REPO:?set KILO_REPO to a clone of Kilo-Org/kilocode at v7.8.32 with bun install --ignore-scripts}
rm -rf "$OUT"; mkdir -p "$OUT/home/.config/kilo" "$OUT/xdg/data" "$OUT/xdg/state" "$OUT/app"
python3 -I - "$SC" "$OUT" "$PROV" <<'PY'
import json, sys, os
sc = json.load(open(sys.argv[1])); out = sys.argv[2]; prov = sys.argv[3]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
base = sc.get("baseURL", "http://192.0.2.1:8788/r/SYNTH/v1")
cfg = sc.get("config") or {"provider": {prov: {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": base, "apiKey": "{env:MOUSEION_PROXY_KEY}"}, "models": {"kit.glm-5.3-flash": {}}}}}
json.dump(cfg, open(os.path.join(out, "home/.config/kilo/kilo.json"), "w"), indent=2)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
PY
[ "$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("gitInit",False))' "$SC")" = True ] && git init -q "$OUT/app"
cd "$OUT/app"
env -i PATH="${RG_DIR:-$HERE/bin}:$PATH" HOME="$OUT/home" TERM=dumb \
  XDG_CONFIG_HOME="$OUT/home/.config" XDG_DATA_HOME="$OUT/xdg/data" XDG_STATE_HOME="$OUT/xdg/state" XDG_CACHE_HOME="$OUT/home/.cache" \
  MOUSEION_PROXY_KEY=proxy-key-placeholder MOUSEION_SCENARIO="$SC" MOUSEION_OUT="$OUT" \
  MOUSEION_DEFINES='{"KILO_VERSION":"7.8.32","KILO_CHANNEL":"latest","KILO_BUILD_KIND":"release","KILO_LIBC":"glibc"}' \
  KILO_MODELS_PATH="${MODELS_JSON:?set MODELS_JSON to a models.dev api.json snapshot}" ${KILO_EXTRA_ENV:-} \
  timeout 240 bun --preload "$HERE/preload.ts" "$REPO/packages/opencode/src/index.ts" run --format=json "$@" -- "$(cat "$OUT/task.txt")" \
  > "$OUT/stdout.txt" 2> "$OUT/stderr.txt" < /dev/null
echo "exit $?"
