#!/usr/bin/env bash
# Runs the published Cline CLI 3.0.75 offline on one scenario, as Mouseion's Harbor wrapper starts it:
#   cline auth -p openai-compatible -k "$API_KEY" -m "$MODELID" -b <base URL>
#   cline -P openai-compatible -k "$API_KEY" -m "$MODELID" --json --yolo --thinking high -- <task> < /dev/null
# in the task directory, with Harbor's env (PROVIDER, API_KEY, MODELID, CLINE_WRITE_PROMPT_ARTIFACTS,
# CLINE_PROMPT_ARTIFACT_DIR), our wrapper's CLINE_NO_AUTO_UPDATE=1 and telemetry opt-out, and Harbor's globalState.json.
#   checks/run_cline.sh <cline> <scenario.json> <out dir>
# <cline>: the npm package's Node wrapper (`node_modules/cline/bin/cline`, which finds and spawns the platform binary of
# `node_modules/@cline/cli-linux-x64`, as on Harbor's PATH; set NODE_DIR to a Node >= 22 bin dir) or the binary itself.
# Both commands run under `netjail` (loopback only, DNS refused, also DNS sent with write/writev) and `strace -f`
# (execve only: which processes ran); the base URL points at checks/jail_model.py (Mouseion's recorder in front of a
# scripted model) on loopback. `env -i` with HOME, PATH (NODE_DIR first), LANG=C.UTF-8 and TZ=UTC.
# Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/execve.log, <out>/cline.jsonl (stdout),
# <out>/cline-stderr.txt, <out>/netjail.log, and leaves <out>/app (the task directory) and <out>/home.
# A scenario's "files" are written into the task directory first; "git": true makes it a repository with one commit.
# Env: NETJAIL (built from tools/netjail/netjail.c).
set -euo pipefail
BIN=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
NETJAIL=${NETJAIL:?set NETJAIL to the netjail launcher}
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec" "$OUT/logs"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
python3 -I - "$SC" "$OUT" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out = sys.argv[2]
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
PY
python3 -I "$HERE/jail_model.py" --port-file "$OUT/port" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" --app "$OUT/app" 2> "$OUT/jail.err" &
JAIL=$!
trap 'kill $JAIL 2>/dev/null || true' EXIT
for _ in $(seq 100); do [ -s "$OUT/port" ] && break; sleep 0.1; done
PORT=$(cat "$OUT/port")
BASE="http://127.0.0.1:$PORT/r/TRIAL/v1"
MODELID=kit.glm-5.3-flash
# Harbor's setup (cline.py run()): globalState.json; then our wrapper's `cline auth` (providers.json with the base URL)
mkdir -p "$OUT/home/.cline/data"
echo '{"welcomeViewCompleted": true, "isNewUser": false}' > "$OUT/home/.cline/data/globalState.json"
# Mouseion's wrapper: telemetry off (core global-settings.json `telemetryOptOut`; the user's decision 11). TELEMETRY=on
# leaves it out, as Harbor alone would.
if [ "${TELEMETRY:-off}" = off ]; then
  mkdir -p "$OUT/home/.cline/data/settings"; echo '{"telemetryOptOut": true}' > "$OUT/home/.cline/data/settings/global-settings.json"
fi
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
cd "$OUT/app"
ENVS=(PATH="${NODE_DIR:+$NODE_DIR:}/usr/local/bin:/usr/bin:/bin" HOME="$OUT/home" LANG=C.UTF-8 TZ=UTC CLINE_NO_AUTO_UPDATE=1)
env -i "${ENVS[@]}" strace -f -qq --seccomp-bpf -e trace=execve,execveat -s 4096 -o "$OUT/execve-auth.log" \
  "$NETJAIL" "$OUT/netjail-auth.log" "$BIN" auth -p openai-compatible -k "$KEY" -m "$MODELID" -b "$BASE" \
  < /dev/null > "$OUT/auth.out" 2>&1 && echo "auth exit=0" || echo "auth exit=$?"
env -i "${ENVS[@]}" PROVIDER=openai-compatible API_KEY="$KEY" MODELID="$MODELID" \
  CLINE_WRITE_PROMPT_ARTIFACTS=1 CLINE_PROMPT_ARTIFACT_DIR="$OUT/logs" \
  timeout "${CLINE_TIMEOUT:-240}" strace -f -qq --seccomp-bpf -e trace=execve,execveat -s 4096 -o "$OUT/execve.log" \
  "$NETJAIL" "$OUT/netjail.log" "$BIN" -P openai-compatible -k "$KEY" -m "$MODELID" --json --yolo ${THINK---thinking high} \
  -- "$TASK" < /dev/null > "$OUT/cline.jsonl" 2> "$OUT/cline-stderr.txt" \
  && echo "cline exit=0" || echo "cline exit=$?"
sleep "${SETTLE:-0.5}"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
