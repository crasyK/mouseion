#!/usr/bin/env bash
# Runs omp 19.2.1's released binary offline on one scenario, as Mouseion's Harbor wrapper starts it:
#   PI_CODING_AGENT_DIR=<agent dir> OMP_PROMPT_PERTURBATION=0 \
#     omp -p --mode json --model kit/kit.glm-5.3-flash --thinking high --session-dir <sessions> "<task>" </dev/null
# in the task directory, `env -i` with HOME, PATH, LANG, TZ, TERM and MOUSEION_PROXY_KEY.
#   checks/run_omp.sh <omp binary> <scenario.json> <out dir>
# omp runs under `netjail` (loopback only, DNS refused and logged); its base URL points at checks/jail_model.py
# (Mouseion's recorder in front of a scripted model) on loopback. models.yml and config.yml are the wrapper's
# (runs/2026-11-27-omp-rec1/omp-models.yml, omp-config.yml) with only the base URL changed; a scenario may set
# "window" (contextWindow) for compaction cases, and "host" (a loopback address, default 127.0.0.1) for the base URL:
# omp sends earlier reasoning back only to a local base URL (127.0.0.1 is; 127.0.0.2, like a real trial's, isn't).
# Writes <out>/recording.jsonl (the proxy's format), <out>/stub.jsonl, <out>/omp.jsonl (stdout), <out>/omp-stderr.txt,
# <out>/netjail.log and leaves <out>/app (the task directory) and <out>/home.
# A scenario's "files" are written into the task directory first; "git": true makes it a repository with one commit;
# "env" ({NAME: value}) adds variables to omp's environment (s18: PI_OPENAI_STREAM_FIRST_EVENT_TIMEOUT_MS).
# Env: NETJAIL (built from tools/netjail/netjail.c).
set -euo pipefail
OMP=$(cd "$(dirname "$1")" && pwd)/$(basename "$1"); SC=$(cd "$(dirname "$2")" && pwd)/$(basename "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../../../.." && pwd)
NETJAIL=${NETJAIL:?set NETJAIL to the netjail launcher}
RUNS="$ROOT/runs/2026-11-27-omp-rec1"
rm -rf "$OUT"; mkdir -p "$OUT/app" "$OUT/home" "$OUT/rec" "$OUT/agent" "$OUT/logs"; OUT=$(cd "$OUT" && pwd)
KEY=mouseion-offline-check-key-0123456789
printf '%s\n' "$KEY" > "$OUT/key.txt"
HOST=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("host", "127.0.0.1"))' "$SC")
python3 -I "$HERE/jail_model.py" --host "$HOST" --port-file "$OUT/port" --scenario "$SC" --out "$OUT/rec" --key-file "$OUT/key.txt" 2> "$OUT/jail.err" &
JAIL=$!
trap 'kill $JAIL 2>/dev/null || true' EXIT
for _ in $(seq 100); do [ -s "$OUT/port" ] && break; sleep 0.1; done
PORT=$(cat "$OUT/port")
python3 -I - "$SC" "$OUT" "$RUNS" "http://$HOST:$PORT/r/TRIAL/v1" <<'PY'
import json, os, subprocess, sys
sc = json.load(open(sys.argv[1])); out, runs, base = sys.argv[2], sys.argv[3], sys.argv[4]
models = open(os.path.join(runs, "omp-models.yml")).read().replace("__BASE_URL__", base)
if sc.get("window"):
    models = models.replace("contextWindow: 200000", f"contextWindow: {sc['window']}")
open(os.path.join(out, "agent", "models.yml"), "w").write(models)
open(os.path.join(out, "agent", "config.yml"), "w").write(open(os.path.join(runs, "omp-config.yml")).read())
for name, text in (sc.get("files") or {}).items():
    p = os.path.join(out, "app", name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(text)
open(os.path.join(out, "task.txt"), "w").write(sc["task"])
if sc.get("git"):
    env = {"PATH": "/usr/bin:/bin", "HOME": os.path.join(out, "home"), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "--allow-empty", "-m", "init"]):
        subprocess.run(cmd, cwd=os.path.join(out, "app"), env=env, check=True)
PY
# a scenario's "hide": binaries left out of PATH (a task image without python3, say)
mkdir -p "$OUT/bin"
HIDE=$(python3 -I -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1])).get("hide", [])))' "$SC")
for d in /usr/local/bin /usr/bin /bin; do for f in "$d"/*; do b=$(basename "$f")
  case " $HIDE " in *" $b "*) continue;; esac
  [ -e "$OUT/bin/$b" ] || ln -s "$f" "$OUT/bin/$b"; done; done
TASK="$(cat "$OUT/task.txt"; printf x)"; TASK="${TASK%x}"
mapfile -t XENV < <(python3 -I -c 'import json,sys; [print(f"{k}={v}") for k, v in (json.load(open(sys.argv[1])).get("env") or {}).items()]' "$SC")
cd "$OUT/app"
env -i PATH="$OUT/bin" HOME="$OUT/home" LANG=C.UTF-8 TZ=UTC TERM=dumb \
  MOUSEION_PROXY_KEY="$KEY" PI_CODING_AGENT_DIR="$OUT/agent" OMP_PROMPT_PERTURBATION=0 ${XENV[@]+"${XENV[@]}"} \
  timeout "${OMP_TIMEOUT:-120}" "$NETJAIL" "$OUT/netjail.log" "$OMP" -p --mode json --model kit/kit.glm-5.3-flash \
  --thinking high --session-dir "$OUT/logs/sessions" -- "$TASK" < /dev/null > "$OUT/omp.jsonl" 2> "$OUT/omp-stderr.txt" \
  && echo "omp exit=0" || echo "omp exit=$?"
sleep "${SETTLE:-0.5}"
kill $JAIL 2>/dev/null || true; wait $JAIL 2>/dev/null || true
cp "$OUT/rec/TRIAL.jsonl" "$OUT/recording.jsonl" 2>/dev/null || : > "$OUT/recording.jsonl"
cp "$OUT/rec/stub.jsonl" "$OUT/stub.jsonl" 2>/dev/null || true
