#!/usr/bin/env bash
# Mouseion, OpenClaw 2026.11.1 recording run 1: the original OpenClaw (Harbor 0.27.0's openclaw adapter, wrapper
# mouseion_openclaw.py) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's
# recording proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the
# run; undoes both on exit. Smoke first: ONLY="fix-git" JOB=openclaw-2026.11.1-smoke ./record-openclaw.sh
set -euo pipefail

JOB=${JOB:-openclaw-2026.11.1-rec1}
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

# Effort: Harbor's option (`--ak reasoning_effort=high` -> `--thinking high`); OpenClaw accepts it because the
# wrapper's model entry says `reasoning: true` (with KIT's contextWindow 524288 and maxTokens 131072). No
# --api-format: Harbor then adds no `api` to the provider, and OpenClaw sends Chat Completions to the custom base URL,
# as shipped. The install takes long (275 MB package, ~650 MB of dependencies): setup timeout x ${SETUP_TIMEOUT_X:-1}
# of Harbor's 1,200 s.
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_openclaw:MouseionOpenClaw -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --ak version=2026.11.1 --ak reasoning_effort=high \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
