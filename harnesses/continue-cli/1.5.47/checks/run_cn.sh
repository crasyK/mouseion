#!/usr/bin/env bash
# Runs the published Continue CLI (`cn`) 1.5.47 offline on one scenario, as Mouseion's Harbor wrapper starts it
# (runs/2026-11-27-continue-cli-rec1/mouseion_continue.py): the config the wrapper writes (cn-config.yaml there, the
# base URL and model filled in; a scenario's "model_extra" lines appended under the model), then
#   cn -p --auto --config <home>/.mouseion-cn/config.yaml <task>
# in the task directory, stdin /dev/null, `env -i` with HOME, PATH (Node 22 and the system's tools, without systemd's and
# without rg, as a Terminal-Bench image), MOUSEION_PROXY_KEY and the wrapper's CONTINUE_CLI_ENABLE_TELEMETRY=0.
#   checks/run_cn.sh <npm install dir (node_modules/@continuedev/cli)> <scenario.json> <out dir>
# cn runs under `netjail` (loopback only, DNS refused: its start-up fetch of api.continue.dev/cn/info ends at a refused
# lookup) with checks/cn-driver.mjs preloaded (logs processes); its base URL points at checks/jail_model.py (Mouseion's
# recorder in front of a scripted model) on loopback.
# Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/driver.jsonl, <out>/cn-stdout.txt,
# <out>/cn-stderr.txt, <out>/netjail.log, <out>/exit.txt and leaves <out>/app (the task directory) and <out>/home.
# A scenario's "files" are written into the task directory first ("home_files" into HOME); "git": true makes it a
# repository with one commit (files listed in "untracked" are written after the commit).
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE22 (a Node 22 bin dir; the wrapper pins
# 22.23.1, whose version the OpenAI SDK's x-stainless-runtime-version header carries).
set -euo pipefail
INST=$(cd "$1" && pwd); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
RUNS=$(cd "$HERE/../../../../runs/2026-11-27-continue-cli-rec1" && pwd)
NETJAIL=${NETJAIL:?set NETJAIL to the netjail launcher}; NODE22=${NODE22:?set NODE22 to a Node 22 bin directory}
CN="$INST/node_modules/@continuedev/cli/dist/cn.js"
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec" "$OUT/tmp"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
python3 -I - "$SC" "$OUT" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
def write(base, files):
    for name, text in (files or {}).items():
        p = os.path.join(base, name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
write(os.path.join(out, "app"), sc.get("files"))
write(os.path.join(out, "home"), sc.get("home_files"))
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
open(os.path.join(out, "model_extra.txt"), "w").write("".join(l + "\n" for l in sc.get("model_extra", [])))
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
write(os.path.join(out, "app"), sc.get("untracked"))
PY
python3 -I "$HERE/jail_model.py" --port-file "$OUT/port" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" 2> "$OUT/jail.err" &
JAIL=$!
trap 'kill $JAIL 2>/dev/null || true' EXIT
for _ in $(seq 100); do [ -s "$OUT/port" ] && break; sleep 0.1; done
PORT=$(cat "$OUT/port")
BASE="http://127.0.0.1:$PORT/r/TRIAL/v1"
MODEL=kit.glm-5.3-flash
# A PATH without systemd's tools and without rg (a Terminal-Bench image has neither; rg would add the Search tool).
mkdir -p "$OUT/bin"
for d in /usr/local/bin /usr/bin /bin; do for f in "$d"/*; do b=$(basename "$f")
  case "$b" in systemd-*|systemctl|busctl|loginctl|journalctl|rg) continue;; esac
  [ -e "$OUT/bin/$b" ] || ln -s "$f" "$OUT/bin/$b"; done; done
# the wrapper's config (the same template file), the scenario's extra model lines appended under the model
CFG="$OUT/home/.mouseion-cn/config.yaml"; mkdir -p "$(dirname "$CFG")"
sed -e "s|__BASE_URL__|$BASE|" -e "s|__MODEL__|$MODEL|g" "$RUNS/cn-config.yaml" > "$CFG"
cat "$OUT/model_extra.txt" >> "$CFG"
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
cd "$OUT/app"
env -i PATH="$NODE22:$OUT/bin" HOME="$OUT/home" TMPDIR="$OUT/tmp" LANG=C.UTF-8 TZ=UTC MOUSEION_PROXY_KEY="$KEY" \
  CONTINUE_CLI_ENABLE_TELEMETRY=0 CN_DRIVER_LOG="$OUT/driver.jsonl" NODE_OPTIONS="--import=$HERE/cn-driver.mjs" \
  timeout "${CN_TIMEOUT:-120}" "$NETJAIL" "$OUT/netjail.log" "$NODE22/node" "$CN" -p --auto --config "$CFG" "$TASK" \
  < /dev/null > "$OUT/cn-stdout.txt" 2> "$OUT/cn-stderr.txt" && echo 0 > "$OUT/exit.txt" || echo $? > "$OUT/exit.txt"
sleep "${SETTLE:-0.5}"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
echo "cn exit=$(cat "$OUT/exit.txt"), $(grep -c . "$OUT/recording.jsonl") requests"
