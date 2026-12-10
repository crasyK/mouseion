#!/usr/bin/env bash
# oc-capture.sh <run-dir> <openclaw.json> [openclaw agent flags...]
# Runs the published openclaw 2026.11.1 (npm, scripts ignored) as Harbor does: `openclaw setup --baseline --workspace .`,
# the config copied to ~/.openclaw/openclaw.json, then `openclaw agent --local --json ... --message <task>`; every
# non-Unix socket refused (nonet); requests recorded by oc-capture-preload.mjs into <run-dir>/capture.jsonl.
set -u
S=/tmp/claude-1000/-home-mark-research/87b146b9-a738-4c73-beed-733ee9eeea5a/scratchpad
R=$1; CFG=$2; shift 2
N24=$HOME/.nvm/versions/node/v24.22.3/bin
OC=$S/oc/inst/node_modules/.bin/openclaw
rm -rf "$R"; mkdir -p "$R/app" "$R/home"
if [ -n "${SEED:-}" ]; then cp -a "$SEED"/. "$R/app"/; fi
TASK=$(cat $S/codex-run1/task.txt)
ENVV=(PATH=$N24:/usr/local/bin:/usr/bin:/bin HOME="$R/home" SHELL=/bin/bash TERM=dumb LANG=C.UTF-8
      OPENAI_API_KEY=sk-placeholder OC_PKG_DIR=$S/oc/inst/node_modules/openclaw OC_CAPTURE="$R/capture.jsonl" NODE_OPTIONS="--import=$S/tools/oc-capture-preload.mjs" ${EXTRA_ENV:-})
cd "$R/app"
env -i "${ENVV[@]}" timeout 120 "$S/tools/nonet" "$OC" setup --baseline --workspace . < /dev/null > "$R/setup.out" 2>&1; echo "setup exit=$?"
mkdir -p "$R/home/.openclaw" && cp "$CFG" "$R/home/.openclaw/openclaw.json"
env -i "${ENVV[@]}" timeout ${TMO:-90} "$S/tools/nonet" "$OC" agent --local --json "$@" --message "$TASK" < /dev/null > "$R/agent.out" 2>&1; echo "agent exit=$?"
python3 -I -c "
import json,sys
n=0
for l in open(sys.argv[1]):
  e=json.loads(l); n+=1
  u=e.get('url') or (str(e.get('origin'))+str(e.get('path')))
  print(e['seq'],e['kind'],e.get('method'),u[:120], len(e.get('body') or '') if e.get('body') else e.get('body_len',''))
" "$R/capture.jsonl" 2>/dev/null | head -60
