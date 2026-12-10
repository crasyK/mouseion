#!/usr/bin/env bash
# Mouseion, OpenHands SDK 1.64.1 recording run 1: the original OpenHands Software Agent SDK as Harbor 0.27.0's
# `openhands-sdk` adapter runs it (Harbor's runner script; wrapper mouseion_openhands_sdk.py: dependency resolution
# frozen at 2026-11-26) on the same 10 Terminal-Bench 2.1 tasks as the round 1 runs, through the homeserver's recording
# proxy. Runs on recording-pc. Pauses the gateway's `fast` model (flag file) and keeps Windows awake for the run; undoes
# both on exit. Smoke first: ONLY="fix-git" JOB=openhands-sdk-1.64.1-smoke ./record-openhands-sdk.sh
set -euo pipefail

JOB=${JOB:-openhands-sdk-1.64.1-rec1}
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

# Effort: Harbor's --ak reasoning_effort=high sets LLM_REASONING_EFFORT, which the SDK sends only for a model it knows
# to reason; `config` (merged by Harbor into LLM_CONFIG beside api_mode) tells it kit.glm-5.3-flash does (the user's
# decision, overnight item 18). The SDK is pinned with --ak version; the wrapper freezes the rest of the resolution.
cd "$HOME/mouseion/tb"
PYTHONPATH="$HERE" "$HOME/.local/bin/harbor" run \
  -a mouseion_openhands_sdk:MouseionOpenHandsSDK -m openai/kit.glm-5.3-flash \
  --base-url "http://192.0.2.1:8788/r/__TRIAL__/v1" --api-key-name MOUSEION_PROXY_KEY \
  --api-format openai_chat_completions --ak version=1.64.1 --ak reasoning_effort=high \
  --ak 'config={"capability_overrides":{"supports_reasoning_effort":true}}' \
  --agent-timeout-multiplier "${AGENT_TIMEOUT_X:-3}" --agent-setup-timeout-multiplier "${SETUP_TIMEOUT_X:-1}" \
  -e docker -p "$TB" "${TASK_ARGS[@]}" -n 4 \
  --jobs-dir "$JOBS" --job-name "$JOB"
echo "harbor finished at $(date -Is)"
