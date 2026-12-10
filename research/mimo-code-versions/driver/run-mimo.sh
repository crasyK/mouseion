#!/usr/bin/env bash
# run-mimo.sh <scenario.json> <outdir> [provider id] [mimo run flags...]   (env: MIMO_REPO, MODELS_JSON, RG_DIR)
# Runs MiMo Code 0.1.17's own `mimo run` from source, offline (preload.ts), with Harbor 0.27.0 mimo.py's config.
set -uo pipefail
SC=$(readlink -f "$1"); OUT=$(readlink -m "$2"); PROV=${3:-openai}; shift 3 || true
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=${MIMO_REPO:?set MIMO_REPO to a clone of XiaomiMiMo/MiMo-Code at v0.1.17 with bun install --ignore-scripts}
rm -rf "$OUT"; mkdir -p "$OUT/home/.config/mimocode" "$OUT/xdg/data" "$OUT/xdg/state" "$OUT/app"
python3 -I - "$SC" "$OUT" "$PROV" <<'PY'
import json, sys, os
sc = json.load(open(sys.argv[1])); out = sys.argv[2]; prov = sys.argv[3]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
base = sc.get("baseURL", "http://192.0.2.1:8788/r/SYNTH/v1")
cfg = sc.get("config") or {"provider": {prov: {"models": {"kit.glm-5.3-flash": {}}, "options": {"baseURL": base, "apiKey": "{env:OPENAI_API_KEY}"}, "npm": "@ai-sdk/openai-compatible"}}}
open(os.path.join(out, "home/.config/mimocode/mimocode.json"), "w").write(json.dumps(cfg, indent=2) + "\n")
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
PY
[ "$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("gitInit",False))' "$SC")" = True ] && git init -q "$OUT/app"
MODEL=${MIMO_MODEL:-$PROV/kit.glm-5.3-flash}
cd "$OUT/app"
env -i PATH="${RG_DIR:-$HERE/bin}:$PATH" HOME="$OUT/home" TERM=dumb \
  XDG_CONFIG_HOME="$OUT/home/.config" XDG_DATA_HOME="$OUT/xdg/data" XDG_STATE_HOME="$OUT/xdg/state" XDG_CACHE_HOME="$OUT/home/.cache" \
  OPENAI_API_KEY=proxy-key-placeholder MIMOCODE_FAKE_VCS=git MOUSEION_SCENARIO="$SC" MOUSEION_OUT="$OUT" \
  MOUSEION_DEFINES='{"MIMOCODE_VERSION":"0.1.17","MIMOCODE_CHANNEL":"latest","MIMOCODE_LIBC":"glibc"}' \
  MIMOCODE_MODELS_PATH="${MODELS_JSON:?set MODELS_JSON to a models.dev api.json snapshot}" ${MIMO_EXTRA_ENV:-} \
  timeout 240 bun --config="$REPO/packages/cli/bunfig.toml" --preload "$HERE/preload.ts" --conditions=browser "$REPO/packages/cli/src/index.ts" --model="$MODEL" run --format=json "$@" --thinking --dangerously-skip-permissions -- "$(cat "$OUT/task.txt")" \
  > "$OUT/stdout.txt" 2> "$OUT/stderr.txt" < /dev/null
echo "exit $?"
