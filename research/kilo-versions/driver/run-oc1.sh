#!/usr/bin/env bash
# run-oc1.sh <version> <scenario.json> <outdir> [provider id] [extra run flags...]
# Runs OpenCode 1.x's own `opencode run` from source (the descendants' parents), offline (preload.ts).
set -uo pipefail
V=$1; SC=$(readlink -f "$2"); OUT=$(readlink -m "$3"); PROV=${4:-kit}; shift 4 || true
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=${OC_REPOS:?set OC_REPOS to a folder with repo-<version> clones of anomalyco/opencode}/repo-$V
rm -rf "$OUT"; mkdir -p "$OUT/home/.config/opencode" "$OUT/xdg/data" "$OUT/xdg/state" "$OUT/app"
python3 -I - "$SC" "$OUT" "$PROV" <<'PY'
import json, sys, os
sc = json.load(open(sys.argv[1])); out = sys.argv[2]; prov = sys.argv[3]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
base = sc.get("baseURL", "http://192.0.2.1:8788/r/SYNTH/v1")
cfg = sc.get("config") or {"provider": {prov: {"models": {"kit.glm-5.3-flash": {}}, "options": {"baseURL": base, "apiKey": "{env:OPENAI_API_KEY}"}, "npm": "@ai-sdk/openai-compatible"}}}
open(os.path.join(out, "home/.config/opencode/opencode.json"), "w").write(json.dumps(cfg, indent=2) + "\n")
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
PY
[ "$(python3 -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("gitInit",False))' "$SC")" = True ] && git init -q "$OUT/app"
cd "$OUT/app"
env -i PATH="${RG_DIR:-$HERE/bin}:$PATH" HOME="$OUT/home" TERM=dumb \
  XDG_CONFIG_HOME="$OUT/home/.config" XDG_DATA_HOME="$OUT/xdg/data" XDG_STATE_HOME="$OUT/xdg/state" XDG_CACHE_HOME="$OUT/home/.cache" \
  OPENAI_API_KEY=proxy-key-placeholder OPENCODE_FAKE_VCS=git MOUSEION_SCENARIO="$SC" MOUSEION_OUT="$OUT" \
  MOUSEION_DEFINES="{\"OPENCODE_VERSION\":\"$V\",\"OPENCODE_CHANNEL\":\"latest\",\"OPENCODE_LIBC\":\"glibc\"}" \
  OPENCODE_MODELS_PATH="${MODELS_JSON:?set MODELS_JSON to a models.dev api.json snapshot}" ${OC_EXTRA_ENV:-} \
  timeout 240 bun --config="$REPO/packages/opencode/bunfig.toml" --preload "$HERE/preload.ts" --conditions=browser "$REPO/packages/opencode/src/index.ts" --model="$PROV/kit.glm-5.3-flash" run --format=json "$@" --thinking --dangerously-skip-permissions -- "$(cat "$OUT/task.txt")" \
  > "$OUT/stdout.txt" 2> "$OUT/stderr.txt" < /dev/null
echo "exit $?"
