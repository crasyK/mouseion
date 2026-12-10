#!/usr/bin/env bash
# Mouseion, pi 1.5.2 recording run 1: the original pi on 10 Terminal-Bench 2.1 tasks through the homeserver's
# recording proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for
# the run; undoes both on exit. Harbor flags checked against `harbor run --help` (0.27.0) on 2026-11-25: -i filters tasks (-t is a registry task).
set -euo pipefail

JOB=pi-1.5.2-rec1
TASKS=(fix-git cobol-modernization overfull-hbox regex-log log-summary-date-ranges sqlite-db-truncate
       nginx-request-logging openssl-selfsigned-cert polyglot-c-py constraints-scheduling)
TB="$HOME/mouseion/tb/terminal-bench-2-1/tasks"
JOBS="$HOME/mouseion/tb/jobs"
KEYFILE="$HOME/.config/mouseion/proxy-key"
FLAG=/mnt/c/llm/control/pause.flag
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe

[ -r "$KEYFILE" ] || { echo "no proxy key at $KEYFILE" >&2; exit 2; }
export MOUSEION_PROXY_KEY="$(cat "$KEYFILE")"

KEEP=
cleanup() {
  rm -f "$FLAG"
  [ -n "$KEEP" ] && kill "$KEEP" 2>/dev/null || true
  echo "cleanup done: pause flag removed (keep-awake ends within 30 s)"
}
trap cleanup EXIT

# Pause fast and wait until its port closes (it frees about 16 GB that the trials need).
touch "$FLAG"
# Keep Windows awake while the pause flag exists (keepawake.ps1 next to this script, at most 4 hours); the supervisor
# drops its own keep-awake while fast is paused. Run 1 used an inline PowerShell command here that failed on quoting.
"$PS" -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w "$(dirname "$(readlink -f "$0")")/keepawake.ps1")" &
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
PYTHONPATH="$HOME/mouseion/harbor_ext" "$HOME/.local/bin/harbor" run \
  -a mouseion_pi:MouseionPi -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --ak version=1.5.2 --ak model_api=openai-completions --ak reasoning_effort=high \
  --ak max_output_tokens=16384 --ak context_window=200000 \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
