#!/usr/bin/env bash
# Mouseion, pi 1.5.2 compaction run: the original pi on long Terminal-Bench 2.1 tasks with a small context window
# in pi's models.json, so that it compacts. Runs on recording-pc through the homeserver's recording proxy.
# Started from record.sh of recording run 1 (runs/2026-11-25-pi-rec1/). Pauses the gateway's `fast` model (flag
# file), keeps Windows awake (keepawake.ps1 next to this script), and removes the flag on exit.
#
#   record-compact.sh <job name> <context window> <task> [<task> ...]
#
# Start it as a user unit so it survives SSH (the unit also removes the flag if the script is killed):
#   systemd-run --user --unit=mouseion-compact1 -p "ExecStopPost=/bin/rm -f /mnt/c/llm/control/pause.flag" \
#     -p StandardOutput=append:$HOME/mouseion/tb/jobs/<job>.console.log -p StandardError=append:... \
#     $HOME/mouseion/bin/record-compact.sh <job> 64000 cobol-modernization ...
set -euo pipefail

JOB=${1:?job name}
WINDOW=${2:?context window}
shift 2
TASKS=("$@")
[ ${#TASKS[@]} -gt 0 ] || { echo "no tasks" >&2; exit 2; }
MAXOUT=16384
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
  echo "cleanup done at $(date -Is): pause flag removed (keep-awake ends within 30 s)"
}
trap cleanup EXIT
trap 'exit 143' TERM INT HUP

echo "job $JOB, window $WINDOW, max output $MAXOUT, tasks ${TASKS[*]}, start $(date -Is)"
# Pause fast and wait until its port closes (it frees about 16 GB that the trials need).
touch "$FLAG"
# Keep Windows awake while the pause flag exists (keepawake.ps1 next to this script, at most 4 hours).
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
  --ak max_output_tokens=$MAXOUT --ak context_window=$WINDOW \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 2 --agent-timeout-multiplier 2 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
