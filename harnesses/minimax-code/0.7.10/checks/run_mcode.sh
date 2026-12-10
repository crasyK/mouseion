#!/usr/bin/env bash
# Runs the published MiniMax Code (mcode) 0.7.10 offline on one scenario, as Mouseion's Harbor wrapper starts it
# (runs/2026-11-27-minimax-code-rec1/mouseion_minimax_code.py): Harbor 0.27.0's configure step (provider remove, provider
# add, sed, cp, the printf append of `agents.default.features.webSearch: false`), the wrapper's patch of
# harbor-config.yaml (thinking.effortOptions + defaultEffort high under the model; dataContribution off), then
#   mcode exec --model custom_provider:harbor-openai/kit.glm-5.3-flash --config <data>/harbor-config.yaml \
#     --permission full --output-format stream-json <task>
# in the task directory, stdin /dev/null, `env -i` with HOME, PATH (Node 22), OPENAI_API_KEY, MINIMAX_DATA_DIR and the
# wrapper's MCODE_DISABLE_TELEMETRY=1, MCODE_DISABLE_EVAL_CAPTURE=1.
#   checks/run_mcode.sh <npm install dir (node_modules/@minimax-ai/code)> <scenario.json> <out dir>
# Every mcode process runs under `netjail` (loopback only, DNS refused: mcode's GETs and metrics to agent.minimax.cn end
# at refused lookups) with checks/mcode-driver.mjs preloaded (logs processes); its base URL points at
# checks/jail_model.py (Mouseion's recorder in front of a scripted model) on loopback.
# Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/driver.jsonl, <out>/mcode.jsonl (stdout),
# <out>/mcode-stderr.txt, <out>/netjail.log, <out>/host.json (the host values a replay needs that no request shows) and
# leaves <out>/app (the task directory), <out>/home and <out>/data (MINIMAX_DATA_DIR during the run: a short directory
# /tmp/mcode-data.XXXXXX, as Harbor's /tmp/harbor-mcode is short, moved to <out>/data afterwards; its path is in
# <out>/data-dir.txt). The data dir's length matters: mcode 0.7.10 starts its mcode-tools integration (an OAuth lease
# broker on a Unix socket <data>/run/mt-XXXXXX/mcode-auth-lease-v1.sock, at most 107 bytes on Linux, else under
# $HOME/.minimax/run) and only when that starts lists the mcode-tools-master skill in the prompt and puts the long
# mcode-tools reminder in the agent context (chunks/chunk-333BNRHP.js: e0o, jRo, QPe). A scratch path is too long.
# A scenario's "files" are written into the task directory first; "git": true makes it a repository with one commit;
# "config_extra" (lines) are appended to harbor-config.yaml (settings the recording run doesn't use: small windows).
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE22 (a Node 22 bin dir; Harbor's wrapper pins
# 22.23.1, whose version the OpenAI SDK's headers carry).
set -euo pipefail
INST=$(cd "$1" && pwd); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
NETJAIL=${NETJAIL:?set NETJAIL to the netjail launcher}; NODE22=${NODE22:?set NODE22 to a Node 22 bin directory}
MCODE="$INST/node_modules/@minimax-ai/code/cli.js"
MODEL=kit.glm-5.3-flash
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec" "$OUT/tmp"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
python3 -I - "$SC" "$OUT" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
open(os.path.join(out, "config_extra.txt"), "w").write("".join(l + "\n" for l in sc.get("config_extra", [])))
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
PY
python3 -I "$HERE/jail_model.py" --port-file "$OUT/port" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" 2> "$OUT/jail.err" &
JAIL=$!
DATA=$(mktemp -d /tmp/mcode-data.XXXXXX); printf '%s\n' "$DATA" > "$OUT/data-dir.txt"
trap 'kill $JAIL 2>/dev/null || true; [ -d "$DATA" ] && mv "$DATA" "$OUT/data"' EXIT
for _ in $(seq 100); do [ -s "$OUT/port" ] && break; sleep 0.1; done
PORT=$(cat "$OUT/port")
BASE="http://127.0.0.1:$PORT/r/TRIAL/v1"
# A PATH without systemd's tools (a Harbor container has none either).
mkdir -p "$OUT/bin"
for d in /usr/local/bin /usr/bin /bin; do for f in "$d"/*; do b=$(basename "$f")
  case "$b" in systemd-*|systemctl|busctl|loginctl|journalctl) continue;; esac
  [ -e "$OUT/bin/$b" ] || ln -s "$f" "$OUT/bin/$b"; done; done
CONFIG="$DATA/config.yaml"; RUNTIME="$DATA/harbor-config.yaml"
ENVV=(PATH="$NODE22:$OUT/bin" HOME="$OUT/home" TMPDIR="$OUT/tmp" LANG=C.UTF-8 TZ=UTC OPENAI_API_KEY="$KEY"
  MINIMAX_DATA_DIR="$DATA" MCODE_DRIVER_LOG="$OUT/driver.jsonl" NODE_OPTIONS="--import=$HERE/mcode-driver.mjs")
J=("$NETJAIL" "$OUT/netjail.log")
cd "$OUT/app"
# Harbor 0.27.0's configure step (harbor/agents/installed/mcode.py _configure_model), with its real newlines
env -i "${ENVV[@]}" "${J[@]}" "$NODE22/node" "$MCODE" provider remove --yes custom_provider:harbor-openai < /dev/null > /dev/null 2>&1 || true
env -i "${ENVV[@]}" "${J[@]}" "$NODE22/node" "$MCODE" provider add --name 'Harbor OpenAI' --base-url "$BASE" \
  --api-format openai-completions --model "$MODEL" --api-key-env OPENAI_API_KEY < /dev/null > "$OUT/provider-add.txt" 2>&1
grep -q '^defaultModel:' "$CONFIG"
sed -i "s|^defaultModel:.*|defaultModel: custom_provider:harbor-openai/$MODEL|" "$CONFIG"
cp "$CONFIG" "$RUNTIME"
printf %s '
agents:
  default:
    features:
      webSearch: false
' >> "$RUNTIME"
# the wrapper's patch (the same awk program as runs/2026-11-27-minimax-code-rec1/mouseion_minimax_code.py)
awk -v model="$MODEL" -f "$HERE/../../../../runs/2026-11-27-minimax-code-rec1/config-patch.awk" "$RUNTIME" > "$RUNTIME.tmp" \
  && mv "$RUNTIME.tmp" "$RUNTIME"
cat "$OUT/config_extra.txt" >> "$RUNTIME"
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
env -i "${ENVV[@]}" MCODE_DISABLE_TELEMETRY=1 MCODE_DISABLE_EVAL_CAPTURE=1 \
  timeout "${MCODE_TIMEOUT:-180}" "${J[@]}" "$NODE22/node" "$MCODE" exec --model "custom_provider:harbor-openai/$MODEL" \
  --config "$RUNTIME" --permission full --output-format stream-json "$TASK" < /dev/null > "$OUT/mcode.jsonl" 2> "$OUT/mcode-stderr.txt" \
  && echo "mcode exit=0" || echo "mcode exit=$?"
sleep "${SETTLE:-0.5}"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
