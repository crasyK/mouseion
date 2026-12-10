#!/usr/bin/env bash
# Runs the published dsh 0.2.2-rc.1 offline on one scenario, as Mouseion's Harbor wrapper starts it:
#   DSH_HOME=<home>/dsh-home dsh headless --patch <patch> --json --permission-mode danger-full-access -- <task>
# in the task directory, stdin /dev/null, `env -i` with HOME, PATH (Node 24) and MOUSEION_PROXY_KEY.
#   checks/run_dsh.sh <npm install dir (node_modules/@deepseek-ai/dsh)> <scenario.json> <out dir>
# dsh runs under `netjail` (loopback only, DNS refused) with checks/dsh-driver.mjs preloaded (logs processes); its
# base URL points at checks/jail_model.py (Mouseion's recorder in front of a scripted model) on loopback. The patch
# is the wrapper's (runs/2026-11-27-dsh-rec1/dsh-patch.yml) with only the base URL changed.
# Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/driver.jsonl, <out>/dsh.jsonl (stdout),
# <out>/dsh-stderr.txt, <out>/netjail.log and leaves <out>/app (the task directory) and <out>/home.
# A scenario's "files" are written into the task directory first; "git": true makes it a repository with one commit.
# Env: NETJAIL (built from tools/netjail/netjail.c), NODE24 (a Node 24 bin dir).
set -euo pipefail
INST=$(cd "$1" && pwd); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd); ENTRY=$(dirname "$HERE"); ROOT=$(cd "$ENTRY/../../.." && pwd)
NETJAIL=${NETJAIL:?set NETJAIL to the netjail launcher}; NODE24=${NODE24:?set NODE24 to a Node 24 bin directory}
DSH="$INST/node_modules/@deepseek-ai/dsh/lib/bin.js"
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
python3 -I - "$SC" "$OUT" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
for name, text in (sc.get("home_files") or {}).items():
    p = os.path.join(out, "home", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
PY
python3 -I "$HERE/jail_model.py" --port-file "$OUT/port" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" 2> "$OUT/jail.err" &
JAIL=$!
trap 'kill $JAIL 2>/dev/null || true' EXIT
for _ in $(seq 100); do [ -s "$OUT/port" ] && break; sleep 0.1; done
PORT=$(cat "$OUT/port")
# the wrapper's patch, or a scenario's own ("patch": a full replacement, for settings the recording run doesn't use)
python3 -I - "$SC" "$OUT/dsh-patch.yml" "$HERE/../../../../runs/2026-11-27-dsh-rec1/dsh-patch.yml" "http://127.0.0.1:$PORT/r/TRIAL/v1" <<'PY'
import json, sys
sc = json.load(open(sys.argv[1]))
text = sc["patch"] if sc.get("patch") else open(sys.argv[3]).read()
open(sys.argv[2], "w").write(text.replace("__BASE_URL__", sys.argv[4]))
PY
# A PATH without systemd's tools: dsh probes `systemd-run --user --scope` at start (dsh-subprocess-local) and would
# start a transient scope on this machine's user manager; a Harbor container has no systemd-run either.
mkdir -p "$OUT/bin"
for d in /usr/local/bin /usr/bin /bin; do for f in "$d"/*; do b=$(basename "$f")
  case "$b" in systemd-*|systemctl|busctl|loginctl|journalctl) continue;; esac
  [ -e "$OUT/bin/$b" ] || ln -s "$f" "$OUT/bin/$b"; done; done
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
cd "$OUT/app"
env -i PATH="$NODE24:$OUT/bin" HOME="$OUT/home" LANG=C.UTF-8 TZ=UTC \
  MOUSEION_PROXY_KEY="$KEY" DSH_DRIVER_LOG="$OUT/driver.jsonl" NODE_OPTIONS="--import=$HERE/dsh-driver.mjs" \
  DSH_HOME="$OUT/home/dsh-home" \
  timeout "${DSH_TIMEOUT:-180}" "$NETJAIL" "$OUT/netjail.log" "$NODE24/node" "$DSH" headless --patch "$OUT/dsh-patch.yml" \
  --json --permission-mode danger-full-access -- "$TASK" < /dev/null > "$OUT/dsh.jsonl" 2> "$OUT/dsh-stderr.txt" \
  && echo "dsh exit=0" || echo "dsh exit=$?"
sleep "${SETTLE:-0.5}"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
