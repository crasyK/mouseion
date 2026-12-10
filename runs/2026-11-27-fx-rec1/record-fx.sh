#!/usr/bin/env bash
# Mouseion, fx 0.0.16 recording run 1: the original fx (Harbor 0.27.0's `fx` adapter, wrapper mouseion_fx.py) on the
# same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's recording proxy. fx accepts plain
# http only on loopback, so the wrapper runs mouseion-fwd inside each trial container on 127.0.0.1:8788, relaying raw
# TCP to the proxy (the user's decisions 6 and 11). Runs on recording-pc. Pauses the gateway's `fast` model (flag file)
# and keeps Windows awake for the run; undoes both on exit. Smoke first: ONLY="fix-git" JOB=fx-0.0.16-smoke ./record-fx.sh
set -euo pipefail

JOB=${JOB:-fx-0.0.16-rec1}
TASKS=(fix-git cobol-modernization overfull-hbox regex-log log-summary-date-ranges sqlite-db-truncate
       nginx-request-logging openssl-selfsigned-cert polyglot-c-py constraints-scheduling)
[ -n "${ONLY:-}" ] && read -r -a TASKS <<< "$ONLY"   # ONLY="fix-git" for a smoke run
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe
HERE="$(dirname "$(readlink -f "$0")")"

[ -r "$KEYFILE" ] || { echo "no proxy key at $KEYFILE" >&2; exit 2; }
export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
# The forwarder the wrapper uploads into each container: the static build of mouseion-fwd.c shipped here.
echo "3e12a3388bf66fe2dfa2c2c9b03b732cc78d748aa47aee80b5247d6c4541fe3c  $HERE/mouseion-fwd" | sha256sum -c --quiet \
  || { echo "mouseion-fwd is not the checked build" >&2; exit 2; }

KEEP=
cleanup() {
  rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  echo "cleanup done: pause flag removed (keep-awake ends within 30 s)"
}
trap cleanup EXIT

touch "$FLAG"
"$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$HERE/keepawake.ps1")" < /dev/null &
KEEP=$!
for _ in $(seq 1 30); do
  (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null || break
  sleep 5
done
if (exec 3<>/dev/tcp/127.0.0.1/8080) 2>/dev/null; then echo "fast did not stop" >&2; exit 3; fi
echo "fast paused at $(date -Is)"

TASK_ARGS=()
for t in "${TASKS[@]}"; do TASK_ARGS+=(-i "$t"); done

# Effort: none. fx's Chat Completions writer has no effort field and the proxy never adds one (the user's decision 11),
# so no --ak reasoning_effort (it would only write `effort` into settings.json, with no effect on the wire).
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_fx:MouseionFx -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions --ak version=0.0.16 \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
