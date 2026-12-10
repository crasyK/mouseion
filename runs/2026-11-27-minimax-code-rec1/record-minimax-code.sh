#!/usr/bin/env bash
# Mouseion, MiniMax Code 0.7.10 recording run 1: the original MiniMax Code (Harbor 0.27.0's mcode adapter, wrapper
# mouseion_minimax_code.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's
# recording proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the
# run; undoes both on exit. Smoke first: ONLY="fix-git" JOB=minimax-code-0.7.10-smoke ./record-minimax-code.sh
set -euo pipefail

JOB=${JOB:-minimax-code-0.7.10-rec1}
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

# Effort: not a Harbor option for mcode (no reasoning_effort capability; `mcode exec --effort` is refused for a custom
# model without levels); the wrapper adds thinking.effortOptions and defaultEffort high to the model entry of
# harbor-config.yaml (config-patch.awk), so mcode sends reasoning_effort "high" (decision 11, item 38).
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_minimax_code:MouseionMCode -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions --ak version=0.7.10 \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
