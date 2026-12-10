#!/usr/bin/env bash
# Mouseion, mini-swe-agent 2.4.6 recording run 1: the original mini-swe-agent on the same 10 Terminal-Bench 2.1 tasks
# as pi's and Hermes's run 1, through the homeserver's recording proxy. Runs on recording-pc. Pauses the gateway's
# `fast` model (flag file) and keeps Windows awake for the run; undoes both on exit. Modelled on
# runs/2026-11-25-hermes-rec1/record-hermes.sh; Harbor flags as there (0.27.0: -i filters tasks).
set -euo pipefail

JOB=${JOB:-mini-swe-agent-2.4.6-rec1}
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
[ -r "$HERE/mouseion_base.py" ] && [ -r "$HERE/mouseion_mini.py" ] || { echo "wrapper files missing in $HERE" >&2; exit 2; }
export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"
# The wrapper freezes uv's resolution at the static check's date (litellm 1.111.0, openai 3.59.0); empty = unpinned.
export MOUSEION_EXCLUDE_NEWER="${MOUSEION_EXCLUDE_NEWER-2026-11-25T23:00:00Z}"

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

cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_mini:MouseionMini -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions --ak version=2.4.6 --ak reasoning_effort=high \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
